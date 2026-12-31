"""Regressions from the connected and offline browser walkthroughs."""

import asyncio
from types import SimpleNamespace

import httpx

from app.providers import client as provider
from app.providers.common import stage
from app.services import jobs
from app.services.chat import respond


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


def test_outage_skips_repeated_waits_then_recovers(monkeypatch, rag):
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
    first = asyncio.run(respond("Who founded Alumnx?", [], evidence=rag))
    assert len(calls) == 2 and "Vijender" in first["answer"]
    second = asyncio.run(respond("Who founded Alumnx?", [], evidence=rag))
    assert "Vijender" in second["answer"] and len(calls) == 2
    assert any(s["name"] == "Gemini temporarily unavailable" for s in second["stages"])
    assert second["usage"]["cost"] == 0
    result = asyncio.run(
        provider.request(
            "fixture", "test-model", {}, [], stage, "Role and skill review"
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
            stage,
            "Evidence selection + sentiment",
        )
    )
    assert result["recovered"] and len(calls) == 4


def test_slow_request_has_a_bounded_fallback(monkeypatch, rag):
    monkeypatch.setenv("GEMINI_API_KEY", "slow")
    monkeypatch.setattr(provider, "REQUEST_BUDGET", 0.02)

    async def stalled(*args):
        await asyncio.sleep(30)

    monkeypatch.setattr(provider, "_send", stalled)
    first = asyncio.run(
        asyncio.wait_for(respond("Who founded Alumnx?", [], evidence=rag), 4)
    )
    assert "Vijender" in first["answer"]
    assert any(s["name"] == "Gemini timeout" for s in first["stages"])
    assert not provider._paused_until
    second = asyncio.run(respond("Who founded Alumnx?", [], evidence=rag))
    assert any(s["name"] == "Gemini timeout" for s in second["stages"])
    assert provider._paused_until
