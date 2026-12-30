"""Hybrid search over PDF passages. A model can select excerpts, never supply facts."""

import asyncio
import math
import os
import re
from collections import Counter, defaultdict
from itertools import pairwise

from . import brain, prompts
from .language import QueryLanguage

STOP = brain.STOP | {
    "s",
    "t",
    "could",
    "put",
    "together",
    "actually",
    "both",
    "but",
    "only",
    "already",
    "right",
    "exactly",
    "here",
    "never",
    "has",
    "each",
    "those",
    "so",
    "us",
    "still",
    "was",
    "just",
    "also",
    "ai",
    "alumnx",
    "fde",
    "am",
    "pm",
}
ALIASES = {
    "price": "fee",
    "pricing": "fee",
    "cost": "fee",
    "fees": "fee",
    "charges": "fee",
    "total": "fee",
    "inclusive": "incl",
    "weekday": "weekdays",
    "class": "session",
    "classes": "session",
    "timing": "time",
    "timings": "time",
    "syllabus": "curriculum",
    "bot": "agent",
    "eval": "evals",
    "tracing": "observability",
    "veterinary": "vet",
    "batch": "cohort",
    "exec": "senior",
    "executive": "senior",
    "programmer": "programming",
    "code": "programming",
    "coding": "programming",
    "require": "experience",
    "recruiter": "hiring",
    "recruiters": "hiring",
    "noticed": "hiring",
    "submissions": "submit",
    "submission": "submit",
    "cutoff": "deadline",
    "founded": "founder",
    "bio": "background",
    "channel": "support",
    "channels": "support",
    "shift": "support",
    "shifts": "support",
    "timetable": "session",
    "place": "rank",
    "intros": "introduction",
    "shop": "store",
    "ki": "the",
    "mein": "in",
    "kya": "what",
    "hai": "is",
    "january": "jan",
    "february": "feb",
    "december": "dec",
}
NUMBERS = dict(
    zip(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
        range(1, 11),
    )
)
NUMBERS.update(
    zip(
        [
            "first",
            "second",
            "third",
            "fourth",
            "fifth",
            "sixth",
            "seventh",
            "eighth",
            "ninth",
            "tenth",
        ],
        range(1, 11),
    )
)


def normalize(text):
    text = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
    text = re.sub(r"\bmulti[ -]modal\b", "multimodal", text)
    text = re.sub(r"\b1:1\b", "one on one", text)
    return " ".join(str(NUMBERS.get(t, t)) for t in brain.words(text))


def terms(text):
    for raw in normalize(text).split():
        if raw in STOP:
            continue
        word = ALIASES.get(raw, raw)
        if word in STOP:
            continue
        yield (
            word[:-1]
            if len(word) > 4 and word.endswith("s") and not word.endswith("ss")
            else word
        )


def contextualize(q, previous):
    query = normalize(q)
    offset = re.search(r"\b(\d+) weeks? (after|before)\b", query)
    if offset and previous:
        week = re.search(r"\bweek (\d+)\b", normalize(previous["question"]))
        if week:
            delta = int(offset[1]) * (1 if offset[2] == "after" else -1)
            return f"week {int(week[1]) + delta} " + query.replace(offset[0], "")
    if previous and re.search(
        r"^(and|also|what about|how much)\b|\b(it|that same|those|its)\b", query
    ):
        return query + " " + normalize(previous["question"])
    return query


class PDFRag:
    def __init__(self, index):
        self.semantic = index
        self.docs = index.docs
        self.language = QueryLanguage(self.docs, set(ALIASES))
        self.postings = defaultdict(dict)
        self.lengths = {}
        for key, doc in self.docs.items():
            freq = Counter(terms(doc["cues"]))
            self.lengths[key] = freq.total()
            for token, count in freq.items():
                self.postings[token][key] = count
        n = len(self.docs)
        self.avg = sum(self.lengths.values()) / n
        self.idf = {
            w: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5))
            for w, p in self.postings.items()
        }

    def rank(self, query):
        tokens = set(terms(query))
        lexical = Counter()
        for word in sorted(tokens & self.postings.keys()):
            for key, count in self.postings[word].items():
                norm = 0.25 + 0.75 * self.lengths[key] / self.avg
                lexical[key] += self.idf[word] * count * 2.2 / (count + 1.2 * norm)
        dense = self.semantic.scores(query)
        pool = {k for k, _ in lexical.most_common(24)} | dense.keys()
        peak = max(lexical.values(), default=1)
        week = re.search(r"\bweek (\d+)\b", query)
        pairs = set(pairwise(query.split()))

        def score(key):
            doc = self.docs[key]
            text = normalize(doc["cues"]).split()
            phrases = len(pairs.intersection(pairwise(text)))
            specific = week and doc["answer"].startswith("Week " + week[1] + " ·")
            body = set(terms(doc["answer"]))
            coverage = len(body & tokens) / max(1, len(tokens))
            status = bool(
                tokens & {"deployed", "already", "current", "explored", "status"}
            )
            return (
                0.43 * lexical[key] / peak
                + 0.57 * dense.get(key, 0)
                + 0.35 * coverage
                + 0.05 * min(phrases, 4)
                + (0.75 if specific else 0)
                + (0.45 if status and doc["kind"] == "text" else 0)
                + (
                    0.42
                    if "session" in tokens and "ist" in body and "session" in body
                    else 0
                )
                + (0.2 if "channel" in query and {"email", "whatsapp"} & body else 0)
            )

        return sorted(pool, key=lambda k: (-score(k), k))[:7], dense

    def offline(self, query, keys, dense):
        """Require local support for the requested attributes when no verifier is available."""
        wanted = set(terms(query))
        if not keys or not wanted:
            return []
        best = keys[0]
        supported = set(terms(self.docs[best]["cues"]))
        unknown = wanted - self.postings.keys()
        if any(w.isdigit() for w in unknown):
            return []
        # A similar passage cannot establish an extra constraint or certify a claim.
        constraints = {
            "guaranteed",
            "guarantee",
            "refund",
            "policy",
            "promise",
            "reply",
            "rate",
            "percent",
            "paid",
            "confirm",
            "minimum",
            "maximum",
            "serial",
            "compulsory",
            "mandatory",
            "brand",
            "holiday",
            "sunday",
            "verified",
            "another",
            "gstin",
            "invoice",
            "brokerage",
            "millisecond",
            "size",
        }
        if (wanted & constraints) - supported:
            return []
        if self.docs[best]["title"].endswith("Success stories") and any(
            self.idf[w] > 4 and w not in supported and not w.isdigit()
            for w in wanted & self.postings.keys()
        ):
            return []
        if len(unknown) > max(2, len(wanted) * 0.5):
            return []
        overlap = wanted & supported
        if not overlap or (
            len(overlap) < 2
            and dense.get(best, 0) < 0.33
            and len(wanted) > 1
            and not overlap & set(terms(self.docs[best]["title"]))
        ):
            return []
        if (
            len(overlap) < len(wanted) * 0.3
            and dense.get(best, 0) < 0.47
            and not overlap & set(terms(self.docs[best]["title"]))
        ):
            return []
        chosen = [best]
        if self.docs[best]["answer"].startswith(("Week ", "Program —")):
            return chosen
        # Complement a row with other rows that supply missing features or amounts.
        remaining = {
            w for w in (wanted & self.postings.keys()) - supported if len(w) > 2
        }
        for key in keys[1:]:
            if not remaining or len(chosen) >= 3:
                break
            doc = self.docs[key]
            matched = remaining & set(terms(doc["cues"]))
            if (
                doc["title"] == self.docs[best]["title"]
                and matched
                and (doc["kind"] == "table" or doc["page"] != self.docs[best]["page"])
            ):
                chosen.append(key)
                remaining -= matched
        return chosen

    async def select(self, q, previous, query, keys, stages):
        choices = {str(i): k for i, k in enumerate(keys, 1)}
        payload = {
            "question": brain.model_text(q),
            "evidence": {
                i: brain.model_text(self.docs[k]["cues"]) for i, k in choices.items()
            },
        }
        if week := re.search(r"\bweek (\d+)\b", query):
            payload["resolved_week"] = week[1]
        if previous:
            payload["previous_question"] = brain.model_text(previous["question"])[:240]
        schema = {
            "ids": {
                "type": "ARRAY",
                "items": {"type": "STRING", "enum": list(choices)},
                "maxItems": 4,
            },
            "mood": {"type": "STRING", "enum": list(brain.LABELS)},
        }
        result = await brain.structured(
            payload, prompts.PDF, schema, "PDF evidence selection", stages
        )
        if result is None:
            return None
        ids = result.get("ids")
        if (
            isinstance(ids, list)
            and len(ids) <= 4
            and all(isinstance(i, str) and i in choices for i in ids)
            and result.get("mood") in brain.LABELS
        ):
            return [choices[i] for i in dict.fromkeys(ids)], result["mood"]
        stages.append(brain.stage("Unverified PDF selection", "Local fallback"))
        return [], None

    async def answer(self, q, history, stages):
        previous = (
            history[-1] if history and history[-1].get("topic") in self.docs else None
        )
        query = contextualize(self.language.clean(q), previous)
        keys, dense = await asyncio.to_thread(self.rank, query)
        stages.append(brain.stage("PDF BM25 and phrase reranking"))
        if dense:
            stages.append(brain.stage("PDF vector retrieval", self.semantic.label))
        result = None
        if keys and os.getenv("GEMINI_API_KEY"):
            result = await self.select(q, previous, query, keys, stages)
        chosen, mood = (
            result if result is not None else (self.offline(query, keys, dense), None)
        )
        if not chosen:
            return {"category": "Unanswered", "answer": brain.MISSING}, mood
        docs = [self.docs[k] for k in chosen]
        excerpts = [
            f"{d['title'].split(' / ')[-1]} (p. {d['page']})\n{d['answer']}"
            for d in docs
        ]
        stages.append(brain.stage("Cited PDF excerpts"))
        return {
            "category": docs[0]["category"],
            "topic": chosen[0],
            "subject": docs[0]["title"],
            "sources": list(dict.fromkeys(d["source"] for d in docs)),
            "answer": "\n\n".join(excerpts),
        }, mood
