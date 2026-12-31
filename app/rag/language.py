"""Conservative query cleanup for knowledge search only."""

import json
import re
from collections import defaultdict
from functools import lru_cache

from .semantic import model_path


def deletes(word, depth):
    """Index short deletion signatures so searches avoid scanning the vocabulary."""
    values = {word}
    for _ in range(depth):
        values |= {w[:i] + w[i + 1 :] for w in values for i in range(len(w))}
    return values


def distance(a, b):
    """Optimal string alignment distance, including adjacent transpositions."""
    older = []
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(previous[j] + 1, row[-1] + 1, previous[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and y == a[i - 2]:
                cost = min(cost, older[j - 2] + 1)
            row.append(cost)
        older, previous = previous, row
    return previous[-1]


@lru_cache(maxsize=1)
def common_words():
    # The cached tokenizer provides a secondary veto against changing real words.
    try:
        data = json.loads((model_path() / "tokenizer.json").read_text(encoding="utf8"))
        return frozenset(data["model"]["vocab"])
    except (OSError, ValueError, KeyError, TypeError):
        return frozenset()


WORD = re.compile(r"\b[a-zA-Z]{4,22}\b")


class QueryLanguage:
    """Only suggest words present in the indexed document."""

    def __init__(self, docs):
        self.index = defaultdict(set)
        self.known = {
            word for doc in docs.values() for word in WORD.findall(doc["cues"].lower())
        }
        for word in self.known:
            for signature in deletes(word, 2 if len(word) >= 6 else 1):
                self.index[signature].add(word)

    def correct(self, word):
        if word in self.known or word in common_words():
            return word
        limit = 2 if len(word) >= 6 else 1
        candidates = {
            c
            for s in deletes(word, limit)
            for c in self.index.get(s, ())
            if abs(len(c) - len(word)) <= limit
        }
        best = []
        for candidate in candidates:
            d = distance(word, candidate)
            if d > limit or (
                d == 2 and (word[:1] != candidate[:1] or word[-1] != candidate[-1])
            ):
                continue
            if d < limit:
                best = []
                limit = d
            best.append(candidate)
        if len(best) == 2:
            short, long = sorted(best, key=len)
            if long == short + "s":
                return long if len(word) >= len(long) else short
        if len(best) == 1:
            return best[0]
        return word
