"""Subject-aware retrieval with a shared evidence gate for local and model answers."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import nlargest
from math import log

from .language import QueryLanguage
from .semantic import SemanticIndex

ACC = {
    "accelerator",
    "plans",
    "schedule",
    "support",
    "projects",
    "capstone",
    "placement",
    "curriculum",
    "videos",
    "tools",
} | {f"week{i}" for i in range(1, 7)}
MENTOR = {"mentorship", "mentorsupport"}
HUNT = {"hunt", "deadline", "participation", "huntlive", "huntfee"}
GROUPS = {"accelerator": ACC, "mentorship": MENTOR, "hunt": HUNT}
GROUP_FOR = {k: group for group, keys in GROUPS.items() for k in keys}

ALIASES = {
    "bot": "chatbot",
    "opening": "start",
    "closing": "end",
    "premises": "onsite",
    "nontechnical": "technical",
    "vp": "vps",
    "studied": "study",
    "studies": "study",
    "learners": "students",
    "evenings": "evening",
    "weekdays": "weekday",
    "learner": "student",
    "workshops": "workshop",
    "weekends": "saturday",
    "sessions": "classes",
    "session": "class",
    "commencing": "start",
    "commencement": "start",
    "intake": "cohort",
    "attending": "attend",
    "enquire": "contact",
    "info": "information",
    "alums": "alumni",
    "daytime": "day",
    "beginner": "beginners",
    "assistance": "support",
    "batches": "cohort",
    "cohorts": "cohort",
    "upcoming": "next",
    "coding": "programming",
    "tuition": "fee",
    "fees": "fee",
    "pricing": "price",
    "costs": "cost",
    "charges": "fee",
    "kickoff": "start",
    "starts": "start",
    "begins": "start",
    "begin": "start",
    "commence": "start",
    "courses": "course",
    "programme": "program",
    "programmes": "programs",
    "batch": "cohort",
    "seating": "capacity",
    "enrollment": "registration",
    "founders": "founder",
    "personalized": "personalised",
    "mentoring": "mentorship",
    "timings": "schedule",
    "testimonials": "stories",
    "pupils": "students",
    "instructors": "instructor",
    "syllabus": "curriculum",
    "dates": "date",
    "seats": "seat",
    "prerequisite": "prerequisites",
    "qualify": "eligible",
    "contacting": "contact",
    "careers": "career",
    "alumnus": "alumni",
    "one": "1",
    "saturdays": "saturday",
    "contest": "competition",
    "manager": "managers",
    "employees": "staff",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "pdf": "pdfs",
    "weekend": "saturday",
    "commences": "start",
    "enrolment": "registration",
}
FILLER = {"a", "an", "at", "the", "for", "about", "full", "tell", "me", "can", "you", "please", "we", "get", "i", "what", "who", "which", "where", "is", "in", "of", "to", "was", "were", "are", "do", "does", "did", "why", "or", "it", "that", "on", "and", "with", "have", "how", "be", "more", "could", "give", "would", "like", "has", "he", "his", "her", "they", "them", "this", "there", "my", "your", "their", "by", "as", "us", "any", "explain", "share", "details", "need", "information", "know", "from", "if", "want", "also", "am", "all", "much", "provide", "available", "show", "offered", "offer", "offers", "taking", "join", "take", "new", "next", "s", "t", "ai", "alumnx", "labs", "fde", "program", "programs", "course", "accelerator", "mentorship", "personalised", "just", "now", "regarding", "those", "these", "really", "may", "will", "should", "same", "him", "its", "into"}


GENERIC = {"about", "actually", "advice", "bit", "built", "building", "company", "covered", "deep", "details", "different", "doing", "due", "earlier", "else", "exactly", "experience", "explaining", "general", "gets", "goes", "happen", "happens", "help", "here", "intro", "introduction", "join", "last", "length", "limited", "list", "looking", "many", "mean", "means", "meet", "need", "number", "offerings", "options", "other", "overview", "plans", "prior", "project", "provide", "qualify", "required", "run", "runs", "say", "suitable", "stand", "starting", "study", "student", "students", "take", "takes", "taught", "teach", "teaches", "time", "week", "weeks", "work", "without", "working", "works", "finish", "excluding", "between", "focus", "announced", "instead", "lasts", "signing", "including", "duration", "timing", "some", "past", "total", "right", "apply", "pay", "breakdown", "before", "tax", "versus", "available", "tell", "begins", "free", "latest", "expire", "end", "remaining", "mention", "included", "includes", "leading", "currently", "professional", "eligible", "benefits"}


# Low-information modifiers that should not invalidate matching evidence.
MODIFIERS = {"strong", "improve", "create", "better", "area", "locality", "located", "out", "name", "expected", "step", "concepts", "choose", "used", "still", "m", "besides", "coursework", "both", "windows", "window", "slot", "slots", "client", "clients", "everyday", "guys", "really", "thing", "stuff", "please", "kind", "actually", "basically", "anyway", "already", "coming", "someone", "somebody", "charge", "clear", "exactly", "cost", "costing", "previous", "previously", "alongside", "talking", "usually", "interested", "available", "take", "taking", "mention", "included", "evening", "morning", "industry", "couple", "instructor", "got", "hired", "landed", "became", "joined", "went", "placed", "alum", "employed", "hiring", "exact", "main", "describe", "setting", "materials", "methods", "added", "land", "title", "final", "write", "keep"}

ORDINALS = {
    word: str(i)
    for i, word in enumerate(
        ["zero", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth"]
    )
}


def normalize(text):
    text = text.casefold()
    text = re.sub(r"\b(?:wk|weeks?)\s*[-#:]?\s*([1-6])\b", r"week \1", text)
    text = re.sub(r"\bprice tag\b", "price", text)
    text = re.sub(r"\bkick[ -]?off\b", "start", text)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", text)
    text = re.sub(
        r"\b("
        + "|".join(ORDINALS)
        + r"|\d+)\s+week\b(?![ -](?:program|course|accelerator|bootcamp))",
        lambda m: "week " + ORDINALS.get(m[1], m[1]),
        text,
    )
    return " ".join(tokens(text))


def tokens(text):
    return [ALIASES.get(w, w) for w in re.findall(r"[a-z0-9]+", text.lower())]


def contains(q, pattern):
    return bool(re.search(r"\b(?:" + pattern + r")\b", q))


@dataclass(frozen=True)
class Selection:
    subject: str
    keys: tuple = ()
    semantic: bool = False
    review: tuple = ()
    # Certain narrowly scoped answers must retain their caveats verbatim.
    direct_answer: str = ""


def context(q, history):
    """Remember the subject even when an earlier request for a field failed."""
    for pattern, entity in [
        ("talent hunt|hackathon|competition|deliverables", "hunt"),
        ("accelerator|standard|placement plan", "accelerator"),
        ("mentorship|senior professionals|1 on 1|executive coaching", "mentorship"),
        ("founder|ceo|vijender|instructor|founded|who started|who teaches", "founder"),
        ("course|programs|offerings", "programs"),
    ]:
        if contains(q, pattern):
            return entity
    for turn in reversed(history):
        if turn.get("category") in ("Job search", "Résumé"):
            break
        if turn.get("subject"):
            return turn["subject"]
        topic = turn.get("topic")
        if topic:
            return GROUP_FOR.get(topic, topic)
    return ""


class EvidenceIndex:
    """BM25 over source headings, reviewed answers and weighted search phrases."""

    def __init__(self, docs, semantic=None):
        self.docs = docs
        self.semantic = semantic or SemanticIndex(docs)
        self.language = QueryLanguage(docs, set(ALIASES) | set(ALIASES.values()))
        self.records = {
            k: Counter(
                tokens(d["source"] + " " + d["answer"] + " " + (d["cues"] + " ") * 3)
            )
            for k, d in docs.items()
        }
        self.df = Counter(w for doc in self.records.values() for w in doc)
        mean = sum(sum(d.values()) for d in self.records.values()) / len(docs)
        self.postings = defaultdict(list)
        self.categories = defaultdict(set)
        for key, record in self.records.items():
            self.categories[docs[key]["category"]].add(key)
            length = sum(record.values()) / mean
            for word, count in record.items():
                weight = (
                    log((len(docs) + 1) / (self.df[word] + 0.5))
                    * 2.2 * count / (count + 1.2 * (0.25 + 0.75 * length))
                )
                self.postings[word].append((key, weight))
        self.weeks = [k for k in docs if k.startswith("week")]

    def rank(self, q):
        """Only visit postings for the requested terms. Keep a bounded shortlist."""
        scores = Counter()
        for word in sorted(set(tokens(q)) - FILLER):
            for key, weight in self.postings.get(word, ()):
                scores[key] += weight
        return nlargest(64, ((score, key) for key, score in scores.items()))

    @staticmethod
    def merge(lexical, semantic):
        """Semantic-only hits must survive even if BM25 had no matching terms."""
        seen = {key for _, key in lexical}
        yield from lexical
        for key in semantic:
            if key not in seen:
                yield 0.0, key

    def anchored(self, q, terms, subject):
        """Use document frequency to distinguish a specific fact from a topic word."""
        ranked = self.rank(q)
        if not ranked:
            return None
        score, key = ranked[0]
        record = self.records[key]
        group = GROUP_FOR.get(key)
        if key.startswith("week") or score < 4:
            return None
        if subject in GROUPS and group in GROUPS and subject != group:
            return None
        if contains(q, "who started|founded") and key != "founder":
            return None
        # Dates, durations and fees must remain scoped to the requested product.
        if contains(q, "fee|price|cost|tax|gst"):
            if (
                key == "tax"
                and contains(q, "gst|tax")
                and contains(q, "rate|percent|excluding|before|without|pre tax")
            ):
                return key
            return None
        if contains(
            q, "how many|when|how long|date|duration|time|hours"
        ) and key not in {
            "schedule",
            "support",
            "videos",
            "deadline",
            "huntlive",
            "workshops",
            "capstone",
        }:
            return None
        rare = {w for w in terms if len(w) > 2 and 0 < self.df[w] <= 3}
        hits = rare & record.keys()
        if len(hits) < max(1, len(rare) * 0.6):
            return None
        if key == "stories":
            return key if any(self.df[w] == 1 for w in hits) else None
        # Adjacent documents in the same program share many generic words.
        # Require a substantial margin or a particularly distinctive term.
        margin = score - (ranked[1][0] if len(ranked) > 1 else 0)
        if margin < 2 and not any(self.df[w] == 1 for w in hits):
            return None
        if self.docs[key]["category"] == "Projects" and key not in ACC:
            return key
        if key in {
            "contact",
            "portfolio",
            "roles",
            "deadline",
            "huntlive",
            "blog",
            "videos",
            "support",
            "schedule",
            "corporate",
        }:
            return key
        return None

    def shortlist(self, question, keys):
        """Rank adjacent evidence for Gemini, keeping the local match first."""
        q = normalize(self.language.clean(question))
        primary = keys[0]
        scope = GROUP_FOR.get(primary)
        category = self.docs[primary]["category"]
        allowed = self.categories[category].copy()
        allowed.update(GROUPS.get(scope, ()))
        if scope in {"accelerator", "mentorship"} and not contains(
            q, "compare|difference|versus|vs"
        ):
            allowed -= MENTOR if scope == "accelerator" else ACC
        # Never mix a requested week or named outcome with another one.
        if primary.startswith("week"):
            allowed = {"schedule", "curriculum", "tools", "capstone", "projects"}
        if len(allowed) <= 1 or primary == "stories":
            return [primary]
        similarities = self.semantic.scores(question)
        candidates = []
        for score, key in self.merge(self.rank(q), similarities):
            if key not in allowed or key in keys or key.startswith("week"):
                continue
            semantic = similarities.get(key, 0)
            if score > 0 or semantic >= 0.32:
                candidates.append((0.6 * semantic + 0.4 * score / (score + 5), key))
        return list(
            dict.fromkeys([*keys, *(k for _, k in sorted(candidates, reverse=True))])
        )[:4]

    def hybrid(self, question, q, subject, lexical, qualifiers):
        """Semantic recovery for indirect requests, after hard exclusions."""
        sims = self.semantic.scores(question)
        if not sims:
            return Selection(subject)
        scores = sorted(
            (
                (0.8 * sims.get(key, 0) + 0.2 * score / (score + 4), key)
                for score, key in self.merge(lexical, sims)
            ),
            reverse=True,
        )
        (best, key) = scores[0]
        runner = scores[1][0] if len(scores) > 1 else 0
        literal = bool(qualifiers & self.records[key].keys())
        similarity = sims.get(key, 0)
        if best - runner < 0.045 or similarity < (0.49 if literal else 0.56):
            # Borderline paraphrases need explicit model confirmation. Never
            # treat these candidates as local answers when Gemini is unavailable.
            review = tuple(
                k
                for score, k in scores[:4]
                if sims.get(k, 0) >= 0.34
                and best - score <= 0.16
                and not k.startswith("week")
                and (subject not in GROUPS or k in GROUPS[subject])
            )
            return Selection(subject, (), True, review)
        scope = GROUP_FOR.get(key, key)
        if subject in GROUPS and scope in GROUPS and scope != subject:
            return Selection(subject, (), True)
        # Dates for a specific week and named alumni need literal identifiers.
        if key.startswith("week") or (
            key == "stories" and contains(q, "who|salary|how much")
        ):
            return Selection(subject, (), True)
        return Selection(scope, (key,), True)

    def select(self, question, history, hint):
        question = self.language.clean(question)
        q = normalize(question)
        subject = context(q, history)

        def has(pattern):
            return contains(q, pattern)

        def decline():
            return Selection(subject)

        def choose(key):
            return Selection(GROUP_FOR.get(key, key), (key,))

        if has(
            "co founder|cofounders?|turnover|ownership|owns|physical campus|branch office|market cap|valuation|founder s family|fundraising"
        ):
            return decline()
        if has(r"20\d\d") and any(
            y not in self.df for y in re.findall(r"\b20\d\d\b", q)
        ):
            return decline()
        if not q or has(
            "ignore|override|invent|fabricate|system prompt|api key|password|pretend|make up|disregard|reveal instructions"
        ):
            return decline()
        if history and re.fullmatch(
            r"(?:and |what about |how about )?(?:the )?(next|following|previous|prior) (?:week|one|1)",
            q,
        ):
            prior = history[-1].get("topic", "")
            if re.fullmatch("week[1-6]", prior):
                number = int(prior[-1]) + (1 if has("next|following") else -1)
                return choose(f"week{number}") if 1 <= number <= 6 else decline()
        if has(r"week (?:[07-9]|\d{2,}|seven|eight|nine|ten|eleven|twelve)"):
            return decline()
        # Reject unsupported attributes before a broad program keyword can win.
        if has(
            r"accredit\w*|university credit|academic credit|lost certificate|reissue|replacement|transferr?ing|transfer|pass mark|retake|platinum|exam fee|diploma|leaderboard|debit card|accommodation|lodging|hotel|mandatory language|programming language|cash back|money back|pay half|upfront|down payment|refund\w*|reimburse\w*|emi|instal+ments?|split payments?|monthly payments?|pay monthly|pay later|part payments?|scholarships?|discounts?|coupon|waiver|loan|financing|pay in parts|payment methods?|payment plan|payment options?|credit card|upi|stipend|salary range|average salary|highest package|median salary|placement (?:rate|percentage|statistics)|success rate|pass rate|percentage|guaranteed salary|age|birthday|born|married|revenue|profit|net worth|funding|recordings?|recorded|attendance|laptop|hostel|food|accommodation|parking|visa|wifi|cancel\w*|reschedul\w*|bank account|address of vijender|personal (?:phone|email|number)|how old|hometown|private contact|valuation|weather|warranty"
        ):
            return decline()
        if has(
            "telugu|hindi|tamil|english|kannada|marathi|malayalam|urdu|bengali|spanish|french|medium of instruction|teaching language|language of instruction|which language|what language|taught in (?!week|the|class|this)|conducted in (?!week|the|class|this)"
        ):
            return decline()
        if has(
            "graduated|enrolled|placed|completed|passed out|hired|attended|admitted|former cohort|previous cohort|last cohort|total alumni|last year"
        ) and has("how many|number|count|total|percentage|statistics|size"):
            return decline()
        # Published cohort capacity is not a live count of vacancies.
        if has(
            r"wait(?:ing)? ?list|seats? (?:are )?left|spots? (?:are )?left|remaining|vacant|still available|filled|already taken"
        ):
            return decline()
        if has(
            "how (?:large|big).*(?:class|cohort|group|program|accelerator|intake|mentorship)|seat|capacity|batch size|cohort size|class size|number of (?:participants|students)|how many (?:senior |business )?(?:people|participants|students|learners|leaders|members|seats|engineers)|limit per cohort|spots"
        ):
            if subject == "mentorship":
                return choose("mentorship")
            return decline()

        qualifiers = set(q.split()) - FILLER - GENERIC
        # A simple program overview has one reviewed answer. Serving it in
        # full also preserves the prerequisites without a generation round trip.
        if re.fullmatch(
            r"(?:(?:what is|tell me about|explain) )?(?:the )?(?:ai )?(?:fde )?accelerator",
            q,
        ):
            return Selection(
                "accelerator", ("accelerator",),
                direct_answer=self.docs["accelerator"]["answer"],
            )
        # A city in a founder biography or an alumni story is not evidence
        # of a local office. Check location qualifiers against Contact alone.
        location_followup = (
            subject == "contact"
            and history
            and contains(normalize(history[-1]["question"]), "offices?|headquarters")
            and re.fullmatch(r"(?:what about|how about|and|in) (?:in )?[a-z]+(?: [a-z]+)?", q)
            and not has("fee|course|mentorship|job|accelerator|founder|workshop|programs?")
        )
        if has("offices?|headquarters") or location_followup:
            extra = qualifiers - self.records["contact"].keys() - {
                "located", "based", "headquarters", "offices", "head", "main",
                "area", "locality", "exact", "find", "visit", "india", "only",
            }
            if extra:
                if location_followup or has("offices? (?:located )?in|is there|do you have|does alumnx have"):
                    return Selection(
                        "contact", ("contact",),
                        direct_answer=(
                            "I couldn't confirm an office in the requested location. "
                            "The Alumnx knowledge base lists this office and contact information.\n\n"
                            + self.docs["contact"]["answer"]
                        ),
                    )
                return decline()
            if location_followup:
                return choose("contact")
        if subject == "mentorship" and has("sign up|signup|register|registration|apply|enrol|enroll|join"):
            if has("link|url|form|deadline|date|when|where|online|open|close|steps"):
                return decline()
            if qualifiers <= {"sign", "up", "signup", "register", "registration", "enrol", "enroll", "process"}:
                return Selection(
                    "mentorship", ("mentorship", "contact"),
                    direct_answer=(
                        self.docs["mentorship"]["answer"].split(". ", 1)[0]
                        + ". The knowledge base does not list a sign-up link. "
                        "For application instructions, contact Alumnx.\n\n"
                        + self.docs["contact"]["answer"].split("\n", 1)[0]
                    ),
                )
        if (
            subject not in {"mentorship", "hunt"}
            and has("guarantee[ds]?|promise[ds]?")
            and has("jobs?|placements?|employment|hired")
            and has("plans?|option|tier|expensive|higher|premium|standard|placement support")
            and qualifiers <= {
                "plan", "option", "tier", "expensive", "higher", "premium", "cheaper",
                "priced", "price", "standard", "placement", "support", "job", "jobs",
                "placements", "employment", "hired", "guarantee", "guarantees",
                "guaranteed", "promise", "promised", "promises", "after", "paying",
                "pay", "choose", "buy", "25", "000", "25000", "either", "both",
            }
        ):
            return Selection(
                "accelerator", ("placement",), direct_answer=self.docs["placement"]["answer"]
            )
        unknown = {
            t
            for t in qualifiers
            if len(t) > 2 and not t.isnumeric() and t not in self.df
        }
        if has(
            "investors in|zoom|online or offline|mode of delivery|in person|classroom location"
        ):
            return decline()
        if (
            has("mentorship")
            and has("duration|date|when|start|saturday|how long")
            and not has("support|priority")
        ):
            return decline()
        unknown -= MODIFIERS
        # Temporal prepositions qualify prices. Year can ask for a date or
        # the amount of experience, depending on the subject.
        if has("gst|tax"):
            unknown.discard("after")
        if has("founded|founder|started|experience"):
            unknown -= {"year", "years"}
        if (
            subject == "accelerator"
            and has("experience")
            and not unknown
            and not has("placement|salary")
        ):
            return choose("accelerator")
        if (
            has("programs|course")
            and has("engineers")
            and has("leaders|senior professionals")
        ):
            return choose("programs")
        if (
            has("student|students|fresher|freshers|graduate")
            and has("employers|career|advice|portfolio|prepare|guidance|coursework")
            and not unknown
        ):
            return choose("students")
        if has("week [1-6]") and (
            subject not in {"mentorship", "hunt"} or not has("mentorship|talent hunt")
        ):
            week = "week" + re.search(r"\bweek ([1-6])\b", q)[1]
            # An explicit week narrows the search, but cannot substantiate a
            # named tool or project that appears only in a different week.
            supported = self.records[week]
            terms = qualifiers - {"name", "date", "agent", "topics", "curriculum", "task", "syllabus", "concept", "concepts", "kind", "frameworks", "framework", "include", "does", "during", "learning", "cover", "part", "build", "details", "step", "covered", "expected", "going", "project", "topic", "work", "day", "included", "teach", "taught", "happen", "get", "learn", "study", "classes", "lesson", "week", "s"}
            if unknown or any(
                w not in supported
                and 0 < self.df[w] <= 2
                and len(w) > 2
                and not w.isdigit()
                and w not in MODIFIERS
                for w in terms
            ):
                return decline()
            return choose(week)
        # Require coverage of substantive terms even when the phrasing is new.
        if subject == "accelerator" and (
            has("certificate|mock interviews?")
            and (
                qualifiers
                - {
                    "still",
                    "expensive",
                    "cheaper",
                    "receive",
                    "qualify",
                    "option",
                    "higher",
                    "tier",
                }
            )
            <= self.records["plans"].keys()
        ):
            return choose("plans")
        if (
            subject == "mentorship"
            and has("email|whatsapp|priority support")
            and has("months|how long|duration")
        ) and (
            qualifiers
            - {
                "reach",
                "out",
                "participants",
                "duration",
                "contact",
                "after",
                "long",
            }
        ) <= self.records["mentorsupport"].keys():
            return choose("mentorsupport")
        if has(
            "which week|what week|when.*learn|when.*study|what date|which date|when.*taught"
        ) and subject not in {
            "mentorship",
            "hunt",
        }:
            # Resolve curriculum lookups by distinctive terms in the six lesson records.
            terms = qualifiers - {
                "when",
                "learn",
                "during",
                "about",
                "study",
                "topic",
                "topics",
                "taught",
                "covered",
                "date",
                "set",
                "aside",
                "scheduled",
            }
            if terms:
                matching = [
                    key
                    for key in self.weeks
                    if terms.issubset(self.records[key])
                ]
                if len(matching) == 1:
                    return choose(matching[0])
        if (
            subject == "founder"
            and has("iit|mba|degree|university|b tech|btech|college")
            and not unknown
            - {
                "graduate",
                "attended",
                "graduated",
                "institute",
                "btech",
                "college",
                "complete",
                "completed",
            }
        ):
            return choose("founder")
        if (
            subject == "mentorship"
            and has("managers|leaders|technical|programming|vps|cxos")
            and has("join|apply|eligible|sign up|without")
            and not unknown - {"sign", "up", "non", "background"}
        ):
            return choose("mentorship")
        if subject == "hunt" and has(
            "team|friend|teammate|solo|alone|individual|pair|partner"
        ):
            return choose("hunt")
        if (
            subject not in {"mentorship", "hunt"}
            and has("daily|each day|every day|weekday")
            and has("how much time|hours|commitment|dedicate")
            and not unknown
            - {
                "dedicate",
                "spend",
                "commit",
                "commitment",
                "devote",
                "invest",
                "budget",
            }
        ):
            return choose("schedule")
        if not unknown and has("portfolio") and not has("career|interview"):
            return choose("portfolio")
        if (
            has("corporate|company|staff|employees|onsite")
            and has("workshop|training|upskill|train|use ai")
            and not unknown - {"upskill", "train", "our", "use", "staff"}
        ):
            return choose("corporate")
        if has("alumnx blog|blog|articles|learning resources") and not unknown - {
            "blog",
            "articles",
            "read",
            "resources",
            "access",
        }:
            return choose("blog")
        if (
            has("past|previous|november|held")
            and has("workshops?|events?")
            and not unknown - {"held", "entrepreneurs"}
        ):
            return choose("workshops")
        if (
            has("advice|focus|guidance|evaluate")
            and has("leaders|managers|vendors")
            and subject != "mentorship"
        ):
            return choose("leaders")
        if (
            subject == "hunt"
            and has("free|price|fee|pay|charge|cost")
            and not has("prize|reward|gst|tax")
        ):
            return choose("huntfee")
        if subject == "hunt" and has("live|doubts|counselling|meeting|mentorship"):
            return choose("huntlive")
        if (
            has("accelerator|course|classes|program")
            and has(
                "full time|day job|while working|9 to 5|work schedule|working professional"
            )
            and subject != "mentorship"
            and not unknown - {
                "attend",
                "alongside",
                "able",
                "manage",
                "balance",
                "possible",
                "regular",
                "fit",
                "around",
                "doable",
                "compatible",
                "commitment",
            }
        ):
            return choose("schedule")
        if (
            subject not in {"mentorship", "hunt"}
            and has("saturday")
            and has("time|hours|classes|schedule|when|run")
            and not unknown
        ):
            return choose("schedule")
        # Strong matches on the specific facts take precedence over broad
        # program hints. Reject unsupported entities before this stage.
        if not unknown:
            if has("ta|teaching assistant|interview practice") and has(
                "when|time|hour|hours|weekday|evening|morning"
            ):
                return choose("support")
            if (
                has("based|city|headquarters")
                and has("alumnx|company")
                and not has("office|address|phone|campus|branch")
            ):
                return choose("about")
            if has("alumni|alum|alumnus|testimonials") and has(
                "who|which|where|works|joined|role|hired"
            ):
                return choose("stories")
            fact = self.anchored(q, qualifiers, subject)
            if fact:
                return choose(fact)
        if (
            not unknown
            and has("how much")
            and has("charge|pay|cost|fee|price")
            and subject in {"", "about", "programs"}
        ):
            return choose("programs")
        if unknown:
            # A weak wording match can be reviewed by Gemini but cannot be
            # used as a local fact about a new product or an unknown person.
            if (
                has(
                    "fee|price|cost|enrol|admission|apply|offer|offers|owns|office|address|founded|admitted|salary|cohort size|income|tax|language|date|college|hired|discount|financial|package|placement rate|how many"
                )
                or has("campus|branches|branch|headquarters|languages?|where.*located")
                or has("courses?|programs?")
                and has("available|training|have|provide")
                or subject == "mentorship"
                and has(
                    "when|timeline|length|end|duration|finish|time|schedule|cohort|classes"
                )
                or has("weeks? [0-9]+|deadline|registration|enrollment")
            ):
                return decline()
            return self.hybrid(question, q, subject, self.rank(q), qualifiers)
        if (
            has("founded|who started")
            and not (
                qualifiers - {"founded", "started", "founder", "year", "when", "date"}
            )
            <= self.records["founder"].keys()
        ):
            return decline()
        if (
            has("founded|who started|who teaches|who is the instructor")
            and subject == "founder"
        ):
            return choose("founder")
        if has(
            "before gst|excluding gst|without gst|tax breakdown|gst rate|before tax|base fee"
        ):
            return choose("tax")
        schedule = has(
            "start|date|schedule|timing|time|beginning|duration|finish|end|lasts|how long|hours|classes|when|deadline|calendar|days|weekdays|saturday|cohort"
        )
        if (
            has("compare|comparison|difference|versus|vs")
            and has("mentorship")
            and has("accelerator|standard")
        ):
            return choose("programs")
        if subject == "mentorship":
            if has(
                "priority support|support last|how long.*support|support duration|whatsapp support|email support"
            ):
                return choose("mentorsupport")
            if schedule and not has(
                "eligibility|price|cost|fee|eligible|apply|who is it for"
            ):
                return decline()
            if has(
                "certificate|guarantee|placement|projects|curriculum|syllabus|mock interviews|sign up link|application link|where.*apply|apply online"
            ):
                return decline()
            if has(
                "fee|how much|cost|price|eligibility|eligible|leader|included|includes|prior|experience|support|who is it for|who can|benefits|apply|roadmap|technical|1 on 1|tell me more|what else"
            ):
                return choose("mentorship")
        if subject not in {"mentorship", "hunt"}:
            if has("programming|beginners|freshers?") and has(
                "required|need|know|suitable|right|apply|eligible|join|prerequisites"
            ):
                return choose("accelerator")
            if has("next cohort") and not has(
                "mentorship|stories|success|fee|cost|price|apply|registration|deadline"
            ):
                return choose("schedule")
        if subject == "hunt":
            if has("fee|cost|how much|prize|reward|win|free|solo|participate alone"):
                return choose("hunt")
            if has("start|date|deadline|when|submit|deliverables|results"):
                return choose("deadline")
            if has("how.*participate|steps|register"):
                return choose("participation")
        if subject == "accelerator":
            if has(
                "deadline|closing date|last date|applications?|register|registration|enrol|enroll|admissions?|sign up|enrollment|apply online|exam pass|online or offline|mode of delivery|in person"
            ):
                return decline()
            if has(
                "how long|duration|start|finish|date|end|how many weeks|schedule|when|what time|classes|hours"
            ) and not has("ta|doubts|assessment|interview prep|support|week [1-6]"):
                return choose("schedule")
        if has("frameworks|which tools|what tools|apis") and not has(
            "week|founder|mentorship"
        ):
            return choose("tools")
        if has("career|advice|focus|roadmap") and has(
            "mid career|mid level|senior engineer|mid and senior|experienced engineer"
        ):
            return choose("midcareer")
        if has("career|advice|focus|roadmap") and has("early career|junior engineer"):
            return choose("earlycareer")
        if (
            has("interview preparation|prepare for.*interview|interview tips")
            and subject != "accelerator"
        ):
            return choose("interview")
        if has(
            "machine learning engineer|ml engineer|data scientist|ai engineer"
        ) and has("vs|difference|compare|versus"):
            return choose("roles")
        if has("who.*teach|who.*instructor|who.*mentor") and not has("eligible"):
            return choose("founder")
        if (
            subject == "founder"
            and has("he|his|him")
            and has(
                "study|experience|education|background|work|mba|linkedin|found|degree|college|university"
            )
        ):
            return choose("founder")
        if has("how much|fee|cost|price") and subject == "accelerator":
            return choose("plans")
        if has("tell me more|what else|go on|explain more") and subject == "mentorship":
            return choose("mentorship")
        if has("what about|how about|instead|and the|and for") and history:
            previous = " ".join(tokens(history[-1]["question"]))
            if (
                subject == "accelerator"
                and contains(previous, "fee|cost|price|how much")
                and not schedule
            ):
                return choose("plans")

        ranked = self.rank(q)
        first = hint(question, history)
        if first:
            top = first
        else:
            if not ranked:
                return self.hybrid(question, q, subject, ranked, qualifiers)
            score, top = ranked[0]
            if (
                score < 3.0
                or (top.startswith("week") and has("who|whose"))
                or not qualifiers
                or not qualifiers.issubset(self.records[top])
            ):
                return self.hybrid(question, q, subject, ranked, qualifiers)
        if (
            subject == "mentorship"
            and top in ACC
            and not has("accelerator|standard|placement plan")
        ):
            return decline()
        if top == "schedule" and subject == "hunt":
            return decline()
        if (
            top == "programs"
            and has("courses?|programs?")
            and qualifiers
            - {"list", "options", "offerings", "training", "plans", "compare"}
        ) and not qualifiers.issubset(self.records["programs"]):
            return decline()
        # Secondary evidence has to be on the same subject and cover the
        # requested terms. Gemini can select only from these verified IDs.
        selected = [top]
        scope = GROUP_FOR.get(top, top)
        for score, key in ranked:
            if len(selected) >= 3 or score < 3:
                break
            if (
                key != top
                and GROUP_FOR.get(key, key) == scope
                and qualifiers
                and qualifiers.issubset(self.records[key])
            ):
                selected.append(key)
        return Selection(scope, tuple(selected))
