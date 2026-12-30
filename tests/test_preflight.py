"""Regressions from the connected and offline browser walkthroughs."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app import brain, jobs, main, provider


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ALUMNX_MCP_URL", "")


def ask(q, *history):
    return asyncio.run(main.respond(q, history))


@pytest.mark.parametrize("city", ["Pune", "Guwahati", "Boston", "New Delhi"])
def test_office_location_uses_contact_evidence_only(city, monkeypatch):
    async def unexpected(*args):
        pytest.fail("A model cannot infer an office from unrelated evidence")

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(brain, "generate", unexpected)
    t = ask(f"Is there an Alumnx office in {city}?")
    assert "couldn't confirm" in t["answer"] and "Hyderabad" in t["answer"]
    assert t["sources"] == [brain.DOCS["contact"]["source"]]


def test_documented_city_and_unrelated_biography():
    t = ask("Do you have an office in Hyderabad?")
    assert t["topic"] == "contact" and "couldn't confirm" not in t["answer"]
    assert "couldn't confirm" in ask("What about Pune?", t)["answer"]
    assert "SIBM Pune" in ask("Where did Vijender get his MBA?")["answer"]


@pytest.mark.parametrize("enabled", [True, False])
def test_direct_answers_with_and_without_provider(monkeypatch, enabled):
    fees = ask("What are the fees for the AI FDE Accelerator?")
    mentor = ask("Tell me about mentorship")
    if enabled:
        monkeypatch.setenv("GEMINI_API_KEY", "test")

    async def unexpected(*args):
        pytest.fail("Unnecessary model request")

    monkeypatch.setattr(brain, "generate", unexpected)
    intro = ask("What is the AI FDE Accelerator?")
    assert "programming" in intro["answer"] and intro["usage"]["input"] == 0
    result = ask("Does the more expensive plan guarantee a job?", fees)
    assert "does not guarantee a job" in result["answer"]
    assert result["usage"]["input"] == 0
    for t in [ask("How do I sign up for mentorship?"), ask("How do I apply?", mentor)]:
        assert "by application" in t["answer"]
        assert "support@alumnx.com" in t["answer"]
        assert len(t["sources"]) == 2 and t["topic"] == "mentorship"
    assert ask("When does mentorship registration open?")["answer"] == brain.MISSING


def test_inline_portal_fields_distinguish_similar_jobs():
    items = jobs.rows(
        "1. Software Engineer at Example\n"
        "Experience: 0-4 yrs | Location: Hyderabad, India | India | Skills: Python, SQL, JavaScript\n"
        "Apply: https://example.org/first\n"
        "2. Software Engineer at Example\n"
        "Experience: 2-5 yrs | Location: Hyderabad, India | Skills: Python, SQL, FastAPI\n"
        "Apply: https://example.org/second"
    )
    results = jobs.rank(items)
    assert len(results) == 2
    assert all(r["location"] == "Hyderabad, India" for r in results)
    assert [r["experience"] for r in results] == ["0-4 yrs", "2-5 yrs"]
    assert "JavaScript" in results[0]["listed_skills"]
    assert "FastAPI" in results[1]["listed_skills"]
    assert all("detail" not in r for r in results)


def test_outage_skips_repeated_waits_then_recovers(monkeypatch):
    now = [50]
    calls = []
    monkeypatch.setattr(provider, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(provider, "retry_delay", lambda response: 0)
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")

    def reply(request):
        calls.append(request)
        if len(calls) <= 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"recovered": True})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(reply), **kw),
    )
    first = ask("Who founded Alumnx?")
    assert len(calls) == 2 and "Vijender" in first["answer"]
    second = ask("Who founded Alumnx?")
    assert "Vijender" in second["answer"] and len(calls) == 2
    assert any(s["name"] == "Gemini temporarily unavailable" for s in second["stages"])
    assert second["usage"]["cost"] == 0
    result = asyncio.run(
        provider.request(
            "fixture", "test-model", {}, [], brain.stage, "Role and skill review"
        )
    )
    assert result["recovered"] and len(calls) == 3
    now[0] += provider.COOLDOWN
    result = asyncio.run(
        provider.request(
            "fixture",
            "test-model",
            {},
            [],
            brain.stage,
            "Evidence selection + sentiment",
        )
    )
    assert result["recovered"] and len(calls) == 4


def test_slow_request_has_a_bounded_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "slow")
    monkeypatch.setattr(provider, "REQUEST_BUDGET", 0.02)

    async def stalled(*args):
        await asyncio.sleep(30)

    monkeypatch.setattr(provider, "_send", stalled)
    first = asyncio.run(asyncio.wait_for(main.respond("Who founded Alumnx?", []), 4))
    assert "Vijender" in first["answer"]
    assert any(s["name"] == "Gemini timeout" for s in first["stages"])
    assert not provider._paused_until
    second = ask("Who founded Alumnx?")
    assert any(s["name"] == "Gemini timeout" for s in second["stages"])
    assert provider._paused_until
