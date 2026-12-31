"""Real provider checks only. Store no prompts, raw exceptions, secrets or URLs."""

import asyncio
import json
import logging
import os
import socket
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from app import brain, jobs, main

REPORT = Path("tmp/live-check.json")


def reason(host):
    try:
        socket.getaddrinfo(host, 443)
    except OSError as exc:
        return f"DNS failure ({exc.errno})"
    return "Provider result unavailable or did not meet the check"


async def gemini():
    if not os.getenv("GEMINI_API_KEY"):
        return {"status": "Missing GEMINI_API_KEY"}
    turn = await main.respond("Who founded Alumnx AI Labs?", [])
    usage = turn["usage"]
    verified = (
        turn["evaluator"] == "Gemini"
        and turn["topic"] == "founder"
        and "Vijender Pochampally" in turn["answer"]
        and usage["input"] > 0
        and usage["output"] > 0
    )
    if not verified:
        return {
            "status": reason("generativelanguage.googleapis.com"),
            "provider_tokens_reported": bool(usage["input"]),
        }
    return {
        "status": "PASS",
        "founder_answer_verified": True,
        "input_tokens": usage["input"],
        "output_tokens": usage["output"],
        "estimated_usd": usage["cost"],
    }


async def paraphrase():
    if not os.getenv("GEMINI_API_KEY"):
        return {"status": "Missing GEMINI_API_KEY"}
    turn = await main.respond("How do I catch a recruiter's eye with my work?", [])
    usage = turn["usage"]
    checked = turn["topic"] == "portfolio" and any(
        s["model"] == "Local MiniLM" for s in turn["stages"]
    )
    return {
        "status": (
            "PASS"
            if checked and turn["evaluator"] == "Gemini"
            else "Review retrieval or provider"
        ),
        "local_semantic_match": checked,
        "evaluator": turn["evaluator"],
        "input_tokens": usage["input"],
        "output_tokens": usage["output"],
        "estimated_usd": usage["cost"],
    }


async def review():
    if not os.getenv("GEMINI_API_KEY"):
        return {"status": "Missing GEMINI_API_KEY"}
    profile = jobs.analyze(Path("docs/Sample-Resume.pdf").read_bytes(), "pdf")
    stages = []
    reviewed = await brain.review_skills(profile, stages)
    focus = reviewed.get("priority", [])
    usage = main.totals(stages)
    verified = bool(
        focus
        and set(focus) <= set(profile["skills"])
        and usage["input"]
        and usage["output"]
    )
    return {
        "status": (
            "PASS" if verified else (stages[-1]["name"] if stages else "No review")
        ),
        "verified_priority_count": len(focus),
        "input_tokens": usage["input"],
        "output_tokens": usage["output"],
        "estimated_usd": usage["cost"],
    }


async def portal(resume=False):
    url = os.getenv("ALUMNX_MCP_URL", "").strip()
    if not url:
        return {"status": "Missing ALUMNX_MCP_URL"}
    if resume:
        profile = jobs.analyze(Path("docs/Sample-Resume.pdf").read_bytes(), "pdf")
        turn = await main.respond("Match my résumé to jobs", [], profile)
    else:
        turn = await main.respond("Find AI Engineer jobs", [])
    matches = turn["jobs"]
    if not matches:
        if turn["answer"].startswith("No openings"):
            return {"status": "MCP replied, no usable links", "links": 0}
        if "connection needs" in turn["answer"]:
            return {"status": "Unexpected MCP URL format"}
        return {"status": reason(urlsplit(url).hostname)}
    unique = {m["url"] for m in matches if m["url"].startswith("https://")}
    valid = len(unique) == len(matches) and all(
        m["title"] and m["why"] for m in matches
    )
    return {
        "status": "PASS" if valid else "Invalid job data",
        "links": len(unique),
        "skill_matches": sum("Shared skills" in m["why"] for m in matches),
    }


async def run():
    logging.disable(logging.CRITICAL)
    REPORT.parent.mkdir(exist_ok=True)
    report = {"started_utc": datetime.now(UTC).isoformat(), "checks": {}}

    def save():
        pending = REPORT.with_suffix(".pending")
        pending.write_text(json.dumps(report, indent=2), encoding="utf8")
        pending.replace(REPORT)

    save()
    for label, check in [
        ("Gemini", gemini),
        ("MiniLM + Gemini", paraphrase),
        ("Gemini skill review", review),
        ("MCP keyword", portal),
        ("MCP resume", lambda: portal(True)),
    ]:
        print("Checking", label, "...")
        try:
            result = await asyncio.wait_for(check(), timeout=40)
        except Exception as exc:  # noqa: BLE001 - isolate probes and report only exception types
            result = {"status": "Error", "error_type": type(exc).__name__}
        report["checks"][label] = result
        print(label, json.dumps(result))
        save()
    report["passed"] = all(r["status"] == "PASS" for r in report["checks"].values())
    save()
    print("Saved", REPORT)
    return report["passed"]


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(run()) else 1)
