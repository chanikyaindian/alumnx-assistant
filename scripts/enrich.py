"""Optional paid ingestion job. Reads only PDF passages. Never reads chat or evaluation data."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.config import load_settings
from app.providers import gemini
from app.providers.common import model_text
from app.rag.pdf_source import load_docs
from app.rag.search_index import COUNT, PROMPT, fingerprint, load, valid
from app.services.chat import totals


def save(path, data):
    with NamedTemporaryFile(
        "w", encoding="utf8", dir=path.parent, delete=False
    ) as stream:
        json.dump(data, stream, ensure_ascii=False)
    Path(stream.name).replace(path)


async def main():
    load_settings()
    os.environ["ALUMNX_ENV"] = "development"
    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("Set GEMINI_API_KEY for search enrichment.")
    docs = load_docs(build=True)
    try:
        existing = load(docs)
    except (ValueError, KeyError, TypeError):
        existing = None
    if existing:
        print("Reusing matching PDF search index.")
        return
    model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    version = fingerprint(docs)
    pending = Path(f"data/overview.pending.{version}.json")
    data = (
        json.loads(pending.read_text(encoding="utf8"))
        if pending.exists()
        else {"fingerprint": version, "model": model, "queries": {}, "usage": []}
    )
    if data["model"] != model:
        raise SystemExit(
            "Resume with the same model or archive the pending file first."
        )
    todo = [k for k in docs if k not in data["queries"]]
    for start in range(0, len(todo), 10):
        if start:
            await asyncio.sleep(4.5)
        keys = {f"p{i}": k for i, k in enumerate(todo[start : start + 10])}
        payload = {name: model_text(docs[k]["cues"]) for name, k in keys.items()}
        spec = {
            name: {
                "type": "ARRAY",
                "minItems": COUNT,
                "maxItems": COUNT,
                "items": {"type": "STRING"},
            }
            for name in keys
        }
        result = await gemini.structured(
            payload, PROMPT, spec, "Search enrichment", data["usage"], max_tokens=2048
        )
        if not valid(result, keys):
            save(pending, data)
            raise SystemExit(
                f"Batch failed at {start}. Retry to resume. {data['usage'][-1:]}"
            )
        data["queries"].update({k: result[name] for name, k in keys.items()})
        save(pending, data)
        print(len(data["queries"]), "/", len(docs), totals(data["usage"]), flush=True)
    if not valid(data["queries"], docs):
        raise SystemExit("Search index incomplete")
    pending.replace("data/overview.search.json")


if __name__ == "__main__":
    asyncio.run(main())
