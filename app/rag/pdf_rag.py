"""Hybrid PDF retrieval and one grounded answer call per uncached question."""

import asyncio
import calendar
import hashlib
import math
import os
import re
from collections import Counter, defaultdict
from itertools import pairwise
from weakref import WeakValueDictionary

from app import prompts
from app.config import use_openai
from app.providers import client as provider
from app.providers import gemini, openai
from app.providers.common import model_text, stage
from app.services.sentiment import LABELS

from . import rerank
from .language import QueryLanguage

FUNCTION_WORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "do",
        "does",
        "did",
        "of",
        "on",
        "at",
        "in",
        "to",
        "for",
        "it",
        "i",
        "you",
        "my",
        "me",
        "what",
        "who",
        "how",
        "where",
        "when",
        "why",
        "which",
        "and",
        "or",
        "can",
        "please",
        "tell",
        "about",
        "s",
        "with",
    ]
)
MAX_CHARS, MAX_PASSAGES = 3400, 6
SCHEMA = {
    "answer": {"type": "STRING"},
    "ids": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": MAX_PASSAGES},
    "mood": {"type": "STRING", "enum": list(LABELS)},
}


MISSING = "I couldn’t find that in the Alumnx knowledge base. You can check with the team at support@alumnx.com."


def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


MONTHS = {
    calendar.month_name[i].casefold(): calendar.month_abbr[i].casefold()
    for i in range(1, 13)
}


def terms(text):
    for word in normalize(text).split():
        if word in FUNCTION_WORDS:
            continue
        if (len(word) > 5 and word.endswith("eed")) or (
            len(word) > 4 and word.endswith("s") and not word.endswith("ss")
        ):
            word = word[:-1]
        yield MONTHS.get(word, word)


CONTACT_VALUE = re.compile(r"(?:[\w.+-]+@[\w.-]+\.\w+|\+?\d(?:[ ().-]?\d){9,14})")


def source_text(doc):
    """Keep labeled contact fields in the published source. Never use for chat or uploads."""
    lines = []
    for line in doc["cues"].splitlines():
        label, sep, value = line.partition(" — ")
        if (
            sep
            and CONTACT_VALUE.fullmatch(value.strip())
            and not re.search(r"(?i)AIza|sk-", value)
        ):
            lines.append(model_text(label) + sep + value)
        else:
            lines.append(model_text(line))
    return "\n".join(lines)


def numbers(text):
    # A clock hour followed by :00 is the same hour. Other minutes, quantities
    # and decimals must still occur in the cited source.
    text = re.sub(r"(?i)\b((?:1[0-2]|[1-9])):00(?=\s*[ap]m\b)", r"\1", text)
    return set(re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d)", "", text)))


def validated(result, choices):
    if not isinstance(result, dict) or result.get("mood") not in LABELS:
        return False
    ids, answer = result.get("ids"), result.get("answer")
    if not isinstance(answer, str) or len(answer) > 1800 or not isinstance(ids, list):
        return False
    if len(ids) > MAX_PASSAGES or not all(
        isinstance(i, str) and i in choices for i in ids
    ):
        return False
    if not ids:
        return not answer.strip()
    cited = " ".join(choices[i] for i in ids)
    return (
        bool(answer.strip())
        and len(ids) == len(set(ids))
        and numbers(answer) <= numbers(cited)
        and not re.search(r"(?i)https?://|www\.|<[^>]+>", answer)
        and set(re.findall(r"[\w.+-]+@[\w.-]+", answer))
        <= set(re.findall(r"[\w.+-]+@[\w.-]+", cited))
    )


class PDFRag:
    def __init__(self, index):
        self.semantic = index
        self.docs = index.docs
        self.language = QueryLanguage(self.docs)
        self.locks = WeakValueDictionary()
        self.postings = defaultdict(dict)
        self.lengths = {}
        self.titles = {}
        self.body = {}
        self.phrases = {}
        self.siblings = defaultdict(list)
        self.definitions = defaultdict(list)
        self.fields = defaultdict(set)
        descendants = Counter()
        fingerprint = hashlib.sha256()
        if search := getattr(index, "search", None):
            fingerprint.update(search.name.encode())
        for k, doc in self.docs.items():
            fingerprint.update(repr((k, doc["source"], doc["cues"])).encode())
            self.titles[k] = set(terms(doc["title"]))
            indexed = doc["answer"]
            parts = doc["title"].split(" / ")
            for level in range(2, len(parts)):
                descendants[" / ".join(parts[:level])] += 1
            for abbr in re.findall(r"\(([A-Z]{2,})\)", indexed):
                self.definitions[abbr.casefold()].append(k)
            for line in indexed.splitlines():
                label, sep, value = line.partition(" — ")
                if sep and CONTACT_VALUE.fullmatch(value.strip()):
                    self.fields[k].update(terms(label))
            # Index currency metadata without changing the supplied evidence.
            if "₹" in indexed:
                indexed += " price fee cost"
            self.body[k] = set(terms(indexed))
            self.phrases[k] = set(pairwise(normalize(doc["cues"]).split()))
            self.siblings[doc["title"]].append(k)
            freq = Counter(terms(doc["title"] + " " + indexed))
            self.lengths[k] = freq.total()
            for word, count in freq.items():
                self.postings[word][k] = count
        # Section introductions provide scope when short searches lack a subject.
        self.overviews = [
            self.siblings[t][0]
            for t, _ in descendants.most_common()
            if self.siblings.get(t)
        ]
        self.version = fingerprint.hexdigest()
        n = len(self.docs)
        self.avg = max(1, sum(self.lengths.values()) / n)
        self.idf = {
            w: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5))
            for w, p in self.postings.items()
        }

    def rank(self, question, previous=None):
        keys, dense, focus, _ = self._retrieve(question, previous)
        return keys, dense, focus

    def _retrieve(self, question, previous=None):
        # Never replace the original question in the embedding or LLM request.
        corrected = " ".join(
            self.language.correct(w) if 4 <= len(w) <= 22 and w.isalpha() else w
            for w in normalize(question).split()[:48]
        )
        focus = set(terms(corrected))
        words = set(terms(question)) | focus
        if focus & self.postings.keys():
            focus = {w for w in focus if len(w) >= 4 or w in self.postings}
        lexical = Counter()
        for word in sorted(words & self.postings.keys()):
            for k, count in self.postings[word].items():
                norm = 0.25 + 0.75 * self.lengths[k] / self.avg
                lexical[k] += self.idf[word] * count * 2.2 / (count + 1.2 * norm)
        if getattr(self.semantic, "search", None):
            dense, suggestions = self.semantic.views(question)
        else:
            dense, suggestions = self.semantic.scores(question), {}
        standalone = dense.copy()
        context = self.docs[previous["topic"]]["title"] if previous else ""
        if context:
            for k, v in self.semantic.scores(context + " " + question).items():
                dense[k] = max(dense.get(k, 0), v)
        pairs = set(pairwise(normalize(question).split())) | set(
            pairwise(corrected.split())
        )
        pool = set(lexical) | dense.keys()
        if context:
            pool.update(self.siblings[context])
        peak = max(lexical.values(), default=1)

        def score(k):
            title, body = self.titles[k], self.body[k]
            path = self.docs[k]["title"].split(" / ")
            # Prefer parent headings for short entity questions. A prior topic
            # breaks ties for follow-ups but never excludes other sections.
            bonus = 0.55 / len(path) if focus and focus <= title else 0
            if context and path[:2] == context.split(" / ")[:2]:
                if focus and focus <= body:
                    bonus += 0.95
                elif context == self.docs[k]["title"]:
                    bonus += 0.22
            return (
                bonus
                + 0.45 * lexical[k] / peak
                + 0.65 * dense.get(k, 0)
                + 0.22 * len(words & body) / max(1, len(words))
                + 0.23 * len(words & title) / max(1, len(title))
                + 0.055 * min(4, len(pairs & self.phrases[k]))
            )

        ranked = sorted(pool, key=lambda k: (-score(k), k))
        # Each retrieval view can nominate evidence independently. Context and
        # repeated headings must not crowd out the standalone query.
        extra = []
        if previous:
            # Preserve referents of ordered lists across turns. Resolve identifiers
            # only within a related table, and leave the standalone slots intact.
            references = numbers(previous.get("answer", ""))
            if references:
                for k in ranked[:2]:
                    if self.docs[k]["kind"] != "table":
                        continue
                    for neighbor in self.siblings[self.docs[k]["title"]]:
                        first_line = self.docs[neighbor]["answer"].splitlines()[0]
                        identifier = re.match(r"^\D{0,32}(\d+)\b", first_line)
                        if identifier and identifier[1] in references:
                            extra.append(neighbor)
                    if extra:
                        break
        if standalone:
            extra.append(max(standalone, key=standalone.get))
        if suggestions:
            extra.append(max(suggestions, key=suggestions.get))
        elif standalone:
            # On a plain PDF index use a structured view. Short table cells can
            # be overshadowed by prose, even if their heading identifies the entity.
            tables = (
                k
                for k in standalone
                if self.docs[k]["kind"] == "table" and self.titles[k] & words
            )
            extra.extend(sorted(tables, key=standalone.get, reverse=True)[:2])
        for word in sorted(words):
            if definitions := self.definitions.get(word):
                # A passing expansion of an acronym can rank above its definition.
                # Give preference to definitions in the opening field of a row.
                key = min(
                    definitions,
                    key=lambda k: (
                        self.docs[k]["answer"].index(f"({word.upper()})"),
                        -score(k),
                    ),
                )
                extra.append(key)
                group = self.siblings[self.docs[key]["title"]]
                pos = group.index(key)
                if (
                    self.docs[key]["kind"] == "table"
                    and pos + 1 < len(group)
                    and self.docs[group[pos + 1]]["kind"] == "text"
                ):
                    extra.append(group[pos + 1])
        extra.extend(k for k, labels in self.fields.items() if labels & words)
        if (
            not context
            and len(focus) <= 6
            and max(standalone.values(), default=0) < 0.4
        ):
            extra.extend(self.overviews[:1])
        ordered = list(dict.fromkeys(ranked[:2] + extra + ranked[2:]))
        return ordered, dense, focus, ranked

    def pack(self, keys, previous=None):
        # Small retrieval units with bounded section expansion. Never cut a
        # table row in half or combine page identities.
        order = keys[: MAX_PASSAGES - bool(previous)]
        if previous:
            order.append(previous["topic"])
        for k in keys[:2]:
            doc = self.docs[k]
            adjacent = self.siblings[doc["title"]]
            pos = adjacent.index(k)
            if doc["kind"] == "text" and len(adjacent) <= 4:
                order.extend(adjacent)
            elif doc["kind"] == "table":
                order.extend(adjacent[max(0, pos - 1) : pos + 2])
        order.extend(keys[:12])
        passages = {}
        size = 0
        for k in dict.fromkeys(order):
            text = source_text(self.docs[k])
            if size + len(text) > MAX_CHARS:
                continue
            passages[k] = text
            size += len(text)
            if len(passages) == MAX_PASSAGES:
                break
        return passages

    def render(self, keys, text, mode):
        if not keys:
            return {
                "category": "Unanswered",
                "answer": MISSING,
                "answer_mode": mode,
            }
        docs = [self.docs[k] for k in keys]
        return {
            "category": docs[0]["category"],
            "topic": keys[0],
            "subject": docs[0]["title"],
            "answer": text,
            "sources": list(dict.fromkeys(d["source"] for d in docs)),
            "answer_mode": mode,
        }

    def fallback(self, keys, dense, words):
        if keys:
            k = keys[0]
            overlap = words & (self.body[k] | self.titles[k])
            similarity = dense.get(k, 0)
            if (
                overlap
                and (len(overlap) >= 2 or words <= overlap or similarity >= 0.33)
                and (not words - self.postings.keys() or similarity >= 0.35)
            ) or (not overlap and similarity >= 0.72):
                return self.render([k], self.docs[k]["answer"], "Local fallback")
        return self.render([], "", "Local fallback")

    async def answer(self, q, history, stages):
        recent = [t for t in history[-3:] if t.get("topic") in self.docs]
        previous = recent[-1] if recent else None
        luna = use_openai()
        api = os.getenv("OPENAI_API_KEY" if luna else "GEMINI_API_KEY")
        # Do not reuse across models, documents, prompts or conversation contexts.
        if not api or history or model_text(q) != q:
            return await self.compute(q, previous, recent, stages, bool(api), luna)
        key = provider.cache_key(
            [self.version, prompts.PDF, SCHEMA, luna, api, " ".join(q.split())]
        )
        async with self.locks.setdefault(key, asyncio.Lock()):
            if hit := provider.lookup(key):
                stages.append(stage("PDF answer cache", "Local cache"))
                response, mood = hit
                return {**response, "answer_mode": "Cache"}, mood
            response, mood = await self.compute(q, previous, recent, stages, True, luna)
            if mood and response.get("sources"):
                provider.remember(key, (response, mood))
            return response, mood

    async def compute(self, q, previous, recent, stages, enabled, luna):
        keys, dense, words, original = await asyncio.to_thread(
            self._retrieve, q, previous
        )
        stages.append(stage("PDF BM25 and spelling variants"))
        if dense:
            stages.append(stage("PDF vector retrieval", self.semantic.label))
        passages = self.pack(keys, previous)
        mode = "GPT-6 Luna" if luna else "Gemini"
        if enabled and passages:
            mapping = {str(i): k for i, k in enumerate(passages, 1)}
            choices = {i: passages[k] for i, k in mapping.items()}
            payload = {"question": model_text(q), "excerpts": choices}
            if recent:
                payload["history"] = [
                    [
                        model_text(t["question"])[:220],
                        model_text(t["answer"])[:280],
                    ]
                    for t in recent[-2:]
                ]
            schema = dict(SCHEMA)
            schema["ids"] = {
                **schema["ids"],
                "items": {"type": "STRING", "enum": list(mapping)},
            }
            generate = openai.luna_answer if luna else gemini.structured
            result = await generate(
                payload, prompts.PDF, schema, mode + " PDF answer", stages
            )
            if validated(result, choices):
                cited = [mapping[i] for i in result["ids"]]
                return self.render(cited, result["answer"].strip(), mode), result[
                    "mood"
                ]
            if result is not None:
                stages.append(
                    stage("Invalid model citation or answer", "Local fallback")
                )
                return self.render([], "", "Local fallback"), None
        else:
            stages.append(
                stage(
                    "Provider disabled" if not enabled else "No PDF evidence",
                    "Local fallback",
                )
            )
        local = self.fallback(original, dense, words)
        # One known word alone cannot establish an unknown qualifier.
        # Only rescue paraphrases with multiple independent corpus matches.
        if (
            not local.get("sources")
            and dense
            and len(words & self.postings.keys()) >= 2
        ):
            match = await asyncio.to_thread(
                rerank.rescue, q, self.docs, original, dense
            )
            if match:
                stages.append(stage("Fallback passage check", "Local cross-encoder"))
                local = self.render(
                    [match], self.docs[match]["answer"], "Local fallback"
                )
        return local, None
