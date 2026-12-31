"""Search-only expansions. These can retrieve PDF IDs but never supply evidence."""

import hashlib
import json
from pathlib import Path

PROMPT = (
    (Path(__file__).parents[1] / "prompts/search.v1.txt")
    .read_text(encoding="utf8")
    .strip()
)
COUNT = 5


def fingerprint(docs):
    digest = hashlib.sha256(PROMPT.encode())
    for key, doc in docs.items():
        digest.update(json.dumps([key, doc["cues"]], ensure_ascii=False).encode())
    return digest.hexdigest()


def valid(entries, keys):
    return (
        isinstance(entries, dict)
        and entries.keys() == set(keys)
        and all(
            isinstance(row, list)
            and len(row) == COUNT
            and all(isinstance(q, str) and 0 < len(q.strip()) <= 200 for q in row)
            for row in entries.values()
        )
    )


def load(docs):
    path = Path("data/overview.search.json")
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf8"))
    if data["fingerprint"] != fingerprint(docs):
        return {}
    if not valid(data["queries"], docs):
        raise ValueError(
            "Invalid search expansions. Rebuild with python -m scripts.enrich."
        )
    return data["queries"]
