"""Run a fixed question bank and synthetic profiles without touching chat history."""

import argparse
import asyncio
import json
import logging
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from app import brain, main
from scripts.benchmark_cases import PROFILES, QUESTIONS, resume


def norm(value):
    return re.sub("[^a-z0-9]+", " ", value.lower()).strip()


def grade(turn, expected):
    if expected == "-":
        return (
            turn["category"] == "Unanswered"
            and turn["answer"] == brain.MISSING
            and not turn["sources"]
        )
    answer = " " + norm(turn["answer"]) + " "
    return bool(turn["sources"]) and all(
        any(" " + norm(term) + " " in answer for term in group.split("/"))
        for group in expected.split(";")
    )


def failures(turn):
    return [s["name"] for s in turn["stages"] if s["model"] == "Local fallback"]


async def pace(turn):
    # The supplied quota is 15 RPM, shared with other users of the project.
    # Leave headroom and keep the first result on throttling, without retrying.
    errors = failures(turn)
    if "Gemini HTTP 429" in errors:
        await asyncio.sleep(60)
    elif errors or turn["usage"]["input"] or turn["evaluator"] == "Gemini":
        await asyncio.sleep(5)


def recover(out, cases):
    """Resume one interrupted run, including a Windows rename left pending."""
    partials = []
    for file in (out, out.with_suffix(".pending"), out.with_suffix(".backup")):
        try:
            record = json.loads(file.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        if not record.get("live_requested") or not record.get("fresh"):
            continue
        previous = [q["question"] for q in record["questions"]]
        profiles = [p["target"] for p in record["profiles"]]
        if previous == [q[2] for q in cases[: len(previous)]] and profiles == [
            r[0] for r in PROFILES[: len(profiles)]
        ]:
            partials.append(record)
    if not partials:
        return None
    best = max(
        partials,
        key=lambda x: (
            x["started"],
            len(x["profiles"]),
            len(x["questions"]),
            bool(x.get("complete")),
        ),
    )
    return None if best.get("complete") else best


def checkpoint(out, report):
    raw = json.dumps(report, indent=2)
    path = out.with_suffix(".pending")
    path.write_text(raw, encoding="utf8")
    for delay in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6):
        try:
            path.replace(out)
            return
        except PermissionError:
            time.sleep(delay)
    out.with_suffix(".backup").write_text(raw, encoding="utf8")
    print("Report locked. Progress is safe in the backup file.")


async def run(live, fresh=False, replay=False):
    cases = QUESTIONS
    if fresh or replay:
        cases = [
            line.split("|")
            for line in Path(__file__)
            .with_name("holdout.txt" if replay else "evaluation.txt")
            .read_text(encoding="utf8")
            .splitlines()
        ]
        assert len(cases) == 70 and all(
            (e == "-") == (i >= 50) for i, (_, e, q) in enumerate(cases)
        )

    logging.disable(logging.CRITICAL)
    out = Path(
        ("tmp/validation-" if fresh else "tmp/replay-" if replay else "tmp/benchmark-")
        + ("live" if live else "local")
        + ".json"
    )
    out.parent.mkdir(exist_ok=True)
    if not live:
        os.environ.update(GEMINI_API_KEY="", ALUMNX_MCP_URL="")
    elif not all(os.getenv(k) for k in ["GEMINI_API_KEY", "ALUMNX_MCP_URL"]):
        raise SystemExit("Check provider configuration in .env")
    report = {
        "started": datetime.now(UTC).isoformat(),
        "live_requested": live,
        "fresh": fresh,
        "profiles": [],
        "questions": [],
    }

    if live and fresh:
        saved = recover(out, cases)
        if saved:
            report = saved
            print(
                "Resuming after",
                len(saved["profiles"]),
                "profiles and",
                len(saved["questions"]),
                "questions",
            )

    def save():
        checkpoint(out, report)

    save()
    for row in PROFILES[len(report["profiles"]) :]:
        p = resume(row)
        item = {"target": row[0], "parsed": p}
        if live:
            turn = await main.respond("Match this resume to jobs", [], p, review=True)
            matches = turn["jobs"]
            urls = {m["url"] for m in matches if m["url"].startswith("https://")}
            item.update(
                retries=[s["name"] for s in turn["stages"] if s["model"] == "Retry"],
                fallback=failures(turn),
                priority=turn["profile"].get("priority", []),
                usage=turn["usage"],
                unique_https=len(urls),
                matches=[{k: m[k] for k in ("title", "why")} for m in matches],
            )
            print(row[0], len(matches), "matches")
        report["profiles"].append(item)
        save()
        if live:
            await pace(turn)
    # Do not route question prompts to the jobs portal, even on misclassification.
    os.environ["ALUMNX_MCP_URL"] = ""
    for i, (group, expected, q) in enumerate(cases, 1):
        if i <= len(report["questions"]):
            continue
        turn = await main.respond(q, [])
        result = {
            "number": i,
            "group": group,
            "expected": expected,
            "question": q,
            "passed": grade(turn, expected),
            "topic": turn["topic"],
            "category": turn["category"],
            "answer": turn["answer"],
            "sources": turn["sources"],
            "usage": turn["usage"],
            "gemini": turn["evaluator"] == "Gemini",
            "retries": [s["name"] for s in turn["stages"] if s["model"] == "Retry"],
            "fallback": failures(turn),
        }
        report["questions"].append(result)
        save()
        print(
            i,
            "/",
            len(cases),
            "OK" if result["passed"] else "Review",
            "Gemini" if result["gemini"] else "Local",
        )
        if live and i < len(cases):
            await pace(turn)
    report["complete"] = True
    save()
    questions = report["questions"]
    for label, rows in [("Knowledge", questions[:50]), ("Unsupported", questions[50:])]:
        print(label, sum(q["passed"] for q in rows), "/", len(rows))
    print("Gemini question evaluations", sum(q["gemini"] for q in questions))
    print(
        "Estimated USD",
        round(
            sum(
                x.get("usage", {}).get("cost", 0)
                for x in questions + report["profiles"]
            ),
            8,
        ),
    )
    print("Finished. Report location", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use configured Gemini and read-only Alumnx MCP.",
    )
    parser.add_argument(
        "--fresh", action="store_true", help="Evaluate the separate holdout bank."
    )
    parser.add_argument(
        "--replay", action="store_true", help="Replay the development holdout set."
    )
    args = parser.parse_args()
    asyncio.run(run(args.live, args.fresh, args.replay))
