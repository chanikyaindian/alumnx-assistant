"""Local sentiment for turns without a model rating."""

import itertools
import math
import re
from collections import Counter

LABELS = ("Happy", "Neutral", "Not happy")
STOP = {
    "a",
    "the",
    "in",
    "on",
    "for",
    "at",
    "of",
    "to",
    "by",
    "is",
    "an",
    "are",
    "how",
    "why",
    "when",
    "can",
    "will",
    "do",
    "does",
    "you",
    "i",
    "we",
    "me",
    "my",
    "our",
    "it",
    "this",
    "that",
    "they",
    "and",
    "or",
    "from",
    "with",
    "which",
    "who",
    "what",
    "about",
    "there",
    "your",
    "tell",
    "give",
    "please",
    "more",
    "any",
    "have",
    "provide",
    "as",
    "if",
    "would",
    "like",
    "know",
    "their",
    "all",
    "also",
    "these",
    "them",
    "want",
    "its",
    "explain",
    "some",
    "be",
    "need",
    "get",
    "show",
    "details",
}


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def features(text):
    w = [
        word
        for word in words(text)
        if word not in STOP
        and word not in {"job", "jobs", "answer", "question", "issue", "work", "very"}
    ]
    return set(w) | {a + "_" + b for a, b in itertools.pairwise(w)}


# Small Bernoulli-style presence model. Treat an unrated question as neutral by default.
EXAMPLES = [
    [
        "thank you helpful",
        "great thanks",
        "perfect exactly right",
        "that worked",
        "amazing awesome good",
        "love this happy",
        "excellent very useful",
        "nice clear helpful",
        "solved my issue",
        "great job",
    ],
    [
        "how much does it cost",
        "tell me more",
        "what is next",
        "find jobs",
        "explain that",
        "when is it",
        "where is that",
        "ok",
        "and the other",
        "show me",
    ],
    [
        "this is wrong",
        "useless",
        "bad answer",
        "frustrated confused",
        "terrible useless",
        "unhappy disappointed",
        "unhelpful",
        "still wrong",
        "does not work",
        "no not what i asked",
        "you missed my question",
        "unhelpful awful",
        "incorrect answer",
        "i hate this",
    ],
]
COUNTS = [
    Counter(f for sample in group for f in features(sample)) for group in EXAMPLES
]


def sentiment(question, history):
    text = question.lower().replace("n't", " not")
    if re.search(
        r"\b(not|never|no)\s+(very |at all )?(good|great|happy|helpful|useful|right|clear|thanks)\b",
        text,
    ):
        return LABELS[2]

    def scores(s):
        return [
            sum(
                math.log(1 + c[f]) * (2 if "_" in f else 1)
                for f in features(s)
                if f not in STOP
            )
            for c in COUNTS
        ]

    points = scores(text)
    points[1] += 0.48
    if history:
        previous = history[-1]
        if previous["question"].casefold() == question.casefold() or re.search(
            r"\b(again|still|already asked)\b", text
        ):
            points[2] += 2.5
        if previous["category"] == "Unanswered" and re.search(
            r"\b(no|why|but|really)\b", text
        ):
            points[2] += 1.8
        if len(words(text)) <= 3 and max(points) < 0.6:
            points[LABELS.index(previous["sentiment"])] += 0.55
    return LABELS[points.index(max(points))]
