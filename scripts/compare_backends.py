"""Paired, warm FastAPI benchmarks in separate interpreters. Use disposable stores."""

import argparse
import asyncio
import hashlib
import json
import logging
import math
import os
import re
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
BANK = "scripts/evaluation.txt"
EDGE_BANK = "scripts/edge_cases.txt"


def load_cases(baseline, edge):
    bank = EDGE_BANK if edge else BANK
    for name in (BANK, "app/knowledge.tsv", "app/topics.tsv", "scripts/benchmark.py"):
        if (baseline / name).read_bytes() != (ROOT / name).read_bytes():
            raise ValueError(f"Different benchmark inputs: {name}")
    cases = [
        row.split("|") for row in (ROOT / bank).read_text(encoding="utf8").splitlines()
    ]

    def norm(q):
        return re.sub("[^a-z0-9]+", " ", q.lower()).strip()

    prompts = [norm(q) for _, _, q in cases]
    if len(cases) != (40 if edge else 70) or len(set(prompts)) != len(cases):
        raise ValueError("Wrong size or repeated question")
    if edge:
        previous = set()
        for name in (
            BANK,
            "scripts/benchmark.txt",
            "scripts/holdout.txt",
            "tests/knowledge_cases.tsv",
            "app/topics.tsv",
        ):
            for row in (ROOT / name).read_text(encoding="utf8").splitlines():
                previous.add(norm(row.split("|")[-1].split("\t")[-1]))
        if previous.intersection(prompts):
            raise ValueError("Edge bank overlaps a previous question")
        for i, (group, _, _) in enumerate(cases):
            if group == "follow-up" and (not i or cases[i - 1][0] != "context"):
                raise ValueError("Follow-up requires an immediately preceding context")
    return cases, hashlib.sha256((ROOT / bank).read_bytes()).hexdigest()


async def worker(version):
    sys.path.insert(0, os.getcwd())
    from app import brain
    from scripts.benchmark import failures, grade

    if version == "scale":
        from app.scale import app
    else:
        from app.main import app
    logging.disable(logging.CRITICAL)
    api_key = os.environ.pop("GEMINI_API_KEY", "")
    os.environ["GEMINI_API_KEY"] = ""
    async with app.router.lifespan_context(app):
        session = None

        async def request(question, follow=False):
            nonlocal session
            if follow:
                owner, host, chat = session
            else:
                host, chat = "bench-" + secrets.token_hex(12), secrets.token_hex(16)
            transport = httpx.ASGITransport(app=app, client=(host, 8080))
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://benchmark",
                cookies={"alumnx": owner} if follow else None,
            ) as client:
                url = "/api/chat/" + chat
                start = time.perf_counter_ns()
                res = await client.post(
                    url, headers={"x-alumnx": "1"}, content=question
                )
                ms = (time.perf_counter_ns() - start) / 1e6
                res.raise_for_status()
                if not follow:
                    session = (client.cookies["alumnx"], host, chat)
                else:
                    history = (await client.get(url)).raise_for_status().json()
                    if len(history) != 2 or history[-1]["question"] != question:
                        raise RuntimeError("Conversation was not retained")
                return res.json(), ms

        warm, _ = await request("How do I catch a recruiter's eye with my work?")
        expected = (
            warm["topic"] == "portfolio"
            if version == "main"
            else any("p. 10" in source for source in warm["sources"])
        )
        if not expected or not any("MiniLM" in s["model"] for s in warm["stages"]):
            raise RuntimeError("MiniLM warmup failed")
        print("ready", flush=True)
        for line in sys.stdin:
            case = json.loads(line)
            os.environ["GEMINI_API_KEY"] = api_key if case["mode"] == "live" else ""
            turn, ms = await request(case["question"], case["group"] == "follow-up")
            result = {
                "version": version,
                "ms": ms,
                "passed": grade(turn, case["expected"]),
                "topic": turn["topic"],
                "answer": turn["answer"],
                "sources": turn["sources"],
                "usage": turn["usage"],
                "evaluator": turn["evaluator"],
                "stages": turn["stages"],
                "fallback": failures(turn),
                "refused": turn["answer"] == brain.MISSING,
                "retries": sum(s["model"] == "Retry" for s in turn["stages"]),
            }
            print(json.dumps(result), flush=True)


def serve(stack, version, folder, env):
    p = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--worker", version],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf8",
        cwd=folder,
        env=env,
    )

    def close():
        p.stdin.close()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait()

    stack.callback(close)
    if p.stdout.readline().strip() != "ready":
        raise RuntimeError(f"{version} failed to start")
    return p


def compare(args):
    baseline = args.main.resolve()
    cases, fingerprint = load_cases(baseline, args.edge)
    config = {**dotenv_values(baseline / ".env"), **os.environ}
    env = dict(
        os.environ,
        PYTHONUTF8="1",
        ALUMNX_MCP_URL="",
        ADMIN_TOKEN="",
        SECURE_COOKIE="0",
        SEMANTIC_SEARCH="1",
        GEMINI_API_KEY="",
        QDRANT_API_KEY="",
        ALUMNX_POSTGRES_DSN=os.environ["TEST_POSTGRES_DSN"],
        QDRANT_URL=os.environ["TEST_QDRANT_URL"],
    )
    env.update(
        GEMINI_MODEL=config.get("GEMINI_MODEL") or "gemini-3.1-flash-lite",
        INPUT_USD_PER_MILLION=config.get("INPUT_USD_PER_MILLION") or "0.25",
        OUTPUT_USD_PER_MILLION=config.get("OUTPUT_USD_PER_MILLION") or "1.50",
    )
    if not env["ALUMNX_POSTGRES_DSN"] or not env["QDRANT_URL"]:
        raise ValueError(
            "Set TEST_POSTGRES_DSN and TEST_QDRANT_URL to isolated services."
        )
    if args.repeats < 1:
        raise ValueError("Provide at least one offline repeat.")
    if args.live:
        env["GEMINI_API_KEY"] = config.get("GEMINI_API_KEY") or ""
        if not env["GEMINI_API_KEY"]:
            raise ValueError("Missing Gemini configuration")
    if args.out is None:
        args.out = ROOT / "tmp" / ("edge.jsonl" if args.edge else "paired.jsonl")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        scratch = stack.enter_context(tempfile.TemporaryDirectory())
        env["DATABASE_PATH"] = str(Path(scratch) / "baseline.db")
        out = stack.enter_context(args.out.open("x", encoding="utf8"))
        subprocess.run(
            [sys.executable, "-m", "scripts.index_knowledge"],
            cwd=ROOT,
            env=env,
            check=True,
        )
        workers = {
            v: serve(stack, v, folder, env)
            for v, folder in (("main", baseline), ("scale", ROOT))
        }
        print("Ready", env["GEMINI_MODEL"], flush=True)
        next_call = 0
        modes = [("offline", i + 1) for i in range(args.repeats)]
        if args.live:
            modes.append(("live", 1))
        for mode, repeat in modes:
            for n, (group, expected, q) in enumerate(cases, 1):
                case = {
                    "mode": mode,
                    "repeat": repeat,
                    "number": n,
                    "group": group,
                    "question": q,
                    "expected": expected,
                    "model": env["GEMINI_MODEL"],
                    "bank_sha256": fingerprint,
                    "bank_size": len(cases),
                }
                for v in (
                    ("main", "scale") if (n + repeat) % 2 == 0 else ("scale", "main")
                ):
                    if mode == "live":
                        time.sleep(max(0, next_call - time.monotonic()))
                    p = workers[v]
                    start = time.monotonic()
                    print(json.dumps(case), file=p.stdin, flush=True)
                    result = json.loads(p.stdout.readline())
                    print(json.dumps({**case, **result}), file=out, flush=True)
                    if mode == "live":
                        errors = result["fallback"]
                        print(
                            n,
                            v,
                            result["passed"],
                            round(result["ms"]),
                            result["usage"]["input"],
                            errors,
                            flush=True,
                        )
                        if errors or result["usage"]["input"]:
                            next_call = start + 4.5 * (1 + result["retries"])
                        if "Gemini HTTP 429" in errors:
                            next_call = time.monotonic() + 61
                        if any(
                            e in errors
                            for e in [
                                "Gemini HTTP 400",
                                "Gemini HTTP 401",
                                "Gemini HTTP 403",
                                "Gemini HTTP 404",
                            ]
                        ):
                            raise RuntimeError(
                                "Check provider credentials, model and request format."
                            )
            print(mode, repeat, "complete", flush=True)


def metrics(rows):
    """Nearest-rank p95 and reported usage, counting one result per request."""
    latency = sorted(r["ms"] for r in rows)
    usage = {
        key: sum(r["usage"][key] for r in rows) for key in ("input", "output", "cost")
    }
    result = {
        "requests": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "mean_ms": round(statistics.mean(latency), 3),
        "median_ms": round(statistics.median(latency), 3),
        "p95_ms": round(latency[math.ceil(0.95 * len(rows)) - 1], 3),
        "input": usage["input"],
        "output": usage["output"],
        "tokens": usage["input"] + usage["output"],
        "configured_usd": round(usage["cost"], 9),
        "gemini": sum(r["evaluator"] == "Gemini" for r in rows),
        "fallback": sum(bool(r["fallback"]) for r in rows),
    }
    return result


def report(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    if not rows or len({(r["bank_sha256"], r["model"]) for r in rows}) != 1:
        raise ValueError("Expected one non-empty run with one question bank and model.")
    size = rows[0].get("bank_size", 70)
    if any(row.get("bank_size", 70) != size for row in rows):
        raise ValueError("Different question bank sizes")
    output = {"model": rows[0]["model"]}
    for mode in sorted({r["mode"] for r in rows}):
        pairs = {}
        for row in rows:
            if row["mode"] != mode:
                continue
            key = (row["repeat"], row["number"])
            pair = pairs.setdefault(key, {})
            if row["version"] in pair:
                raise ValueError(f"Duplicate observation {key}")
            pair[row["version"]] = row
        expected_pairs = {
            (repeat, number)
            for repeat in range(1, max(k[0] for k in pairs) + 1)
            for number in range(1, size + 1)
        }
        if set(pairs) != expected_pairs or any(
            set(pair) != {"main", "scale"}
            or pair["main"]["question"] != pair["scale"]["question"]
            or pair["main"].get("expected") != pair["scale"].get("expected")
            for pair in pairs.values()
        ):
            raise ValueError(f"Incomplete or mismatched {mode} run.")
        both = [
            pair
            for pair in pairs.values()
            if all(r["evaluator"] == "Gemini" for r in pair.values())
        ]
        output[mode] = {
            version: metrics([pair[version] for pair in pairs.values()])
            for version in ("main", "scale")
        }
        if both:
            output["matched_gemini"] = {
                version: metrics([pair[version] for pair in both])
                for version in ("main", "scale")
            }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("main", "scale"), help=argparse.SUPPRESS)
    parser.add_argument("--main", type=Path, default=ROOT.parent / "alumnx")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--edge",
        action="store_true",
        help="Run edge cases including contextual follow-ups",
    )
    parser.add_argument(
        "--live", action="store_true", help="Also make metered Gemini calls"
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="Summarize an existing JSONL file without calling providers",
    )
    args = parser.parse_args()
    if args.worker:
        asyncio.run(worker(args.worker))
    elif args.report:
        report(args.report)
    else:
        compare(args)
        report(args.out)
