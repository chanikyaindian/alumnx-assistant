"""Measure isolated PDF turns with the real retriever and optional paid provider."""

import argparse
import asyncio
import json
import math
import os
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import mean

import httpx
from qdrant_client import QdrantClient

from app.config import load_settings
from app.providers.client import transport
from app.rag.pdf_rag import PDFRag
from app.rag.pdf_source import pdf_index
from app.services.chat import respond

from .scoring import grade


def cases():
    rows = []
    for line in (
        Path(__file__).with_name("edge40.txt").read_text(encoding="utf8").splitlines()
    ):
        group, expected, question, pages, facts = line.split("|")
        if group == "follow-up" and (not rows or rows[-1][0] != "context"):
            raise ValueError("Follow-up missing its context")
        rows.append((group, expected, question, pages, facts))
    return rows


def metrics(rows):
    times = sorted(r["ms"] for r in rows)
    return {
        "turns": len(rows),
        "literal_matches": sum(r["match"] for r in rows),
        "modes": dict(Counter(r["turn"].get("answer_mode", "Other") for r in rows)),
        "mean_ms": round(mean(times), 1),
        "p95_ms": times[math.ceil(len(times) * 0.95) - 1],
        **{
            name: round(sum(r["turn"]["usage"][name] for r in rows), 9)
            for name in ("input", "output", "cost")
        },
    }


async def measure(rag, live=False):
    rows = []
    previous = []
    for group, expected, q, pages, facts in cases():
        if group != "follow-up":
            previous = []
        start = time.perf_counter()
        turn = await respond(q, previous, evidence=rag)
        elapsed = time.perf_counter() - start
        previous.append(turn)
        rows.append(
            {
                "group": group,
                "pages": pages,
                "expected": facts,
                "match": grade(turn, expected),
                "ms": round(elapsed * 1000, 1),
                "turn": turn,
            }
        )
        if live:
            # Also applies after a failed provider request. The client limits retries.
            await asyncio.sleep(max(0, 4.5 - elapsed))
    return rows


async def run(mode):
    load_settings()
    key = "OPENAI_API_KEY" if mode == "openai" else "GEMINI_API_KEY"
    live = mode != "offline"
    if live and not os.getenv(key):
        raise SystemExit(f"Set {key} for this benchmark.")
    os.environ.update(
        ALUMNX_ENV="development",
        RAG_PROVIDER=mode,
        ALUMNX_MCP_URL="",
        ALUMNX_POSTGRES_DSN="",
    )
    if not live:
        os.environ.update(GEMINI_API_KEY="", OPENAI_API_KEY="")
    with closing(QdrantClient(":memory:")) as db:
        index = pdf_index(db, build=True)
        index.build()
        rag = PDFRag(index)
        async with httpx.AsyncClient(timeout=httpx.Timeout(17, connect=3)) as client:
            token = transport.set(client)
            try:
                rows = await measure(rag, live)
            finally:
                transport.reset(token)
    return {
        "mode": mode,
        "collection": index.name,
        "summary": metrics(rows),
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=["offline", "gemini", "openai"], default="offline"
    )
    parser.add_argument(
        "--out", type=Path, help="Write full answers and timings to a JSON file"
    )
    args = parser.parse_args()
    report = asyncio.run(run(args.mode))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8"
        )
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
