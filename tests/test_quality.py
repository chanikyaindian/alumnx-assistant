"""Offline checks of provider behavior, evidence controls and recommendation quality."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.providers import client as provider
from app.providers import gemini
from app.services import jobs
from app.services.chat import totals


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("ALUMNX_MCP_URL", "")
    monkeypatch.setenv("INPUT_USD_PER_MILLION", "0.25")
    monkeypatch.setenv("OUTPUT_USD_PER_MILLION", "1.50")
    monkeypatch.setattr(provider, "_recent", {})
    monkeypatch.setattr(provider, "_cache", provider.OrderedDict())


def transport(monkeypatch, codes, retry_after=None):
    calls = []

    def fake(req):
        calls.append(req)
        value = {"ids": ["1"], "answer": "Vijender Pochampally", "mood": "Happy"}
        return httpx.Response(
            codes[len(calls) - 1],
            headers={"Retry-After": retry_after} if retry_after else {},
            json={
                "usageMetadata": {"promptTokenCount": 100, "totalTokenCount": 120},
                "candidates": [{"content": {"parts": [{"text": json.dumps(value)}]}}],
            },
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(fake), **kw),
    )
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    return calls


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
def test_retry_and_zero_charge_cache(monkeypatch, code, rag):
    calls = transport(monkeypatch, [code, 200], "1" if code == 429 else None)

    async def ask():
        return await rag.answer("Who founded Alumnx?", [], usage)

    usage = []
    result = asyncio.run(ask())
    assert result[0]["answer"] == "Vijender Pochampally" and len(calls) == 2
    assert any(s["model"] == "Retry" for s in usage)
    assert totals(usage) == {"input": 100, "output": 20, "cost": 0.000055}
    usage = []
    assert asyncio.run(ask())[0]["answer"] == result[0]["answer"]
    assert len(calls) == 2 and usage[0]["model"] == "Local cache"
    assert totals(usage) == {"input": 0, "output": 0, "cost": 0}


@pytest.mark.parametrize(
    "codes,delay", [([429], "30"), ([400], None), ([401], None), ([503, 503], None)]
)
def test_no_retry_storm(monkeypatch, codes, delay, rag):
    calls = transport(monkeypatch, codes, delay)
    usage = []
    assert asyncio.run(gemini.structured({}, "Test", {}, "Test", usage)) is None
    assert len(calls) == len(codes) and not provider._cache
    assert usage[-1]["model"] == "Local fallback"


def test_expiry_and_request_limit(monkeypatch):
    from types import SimpleNamespace

    now = [100]
    monkeypatch.setattr(provider, "time", SimpleNamespace(monotonic=lambda: now[0]))
    provider.remember(b"question", "answer")
    assert all(provider.reserve("fixture", "model") for _ in range(15))
    assert not provider.reserve("fixture", "model")
    now[0] += 60
    assert provider.reserve("fixture", "model")
    now[0] += provider.TTL
    assert provider.lookup(b"question") is None


def test_private_history_never_cached(monkeypatch, rag):
    calls = transport(monkeypatch, [200, 200])
    context = [
        {
            "question": "me@example.org",
            "answer": "Already asked",
            "topic": next(iter(rag.docs)),
        }
    ]
    for _ in range(2):
        asyncio.run(rag.answer("Who founded Alumnx?", context, []))
    assert not provider._cache and len(calls) == 2
    assert all(b"me@example.org" not in c.content for c in calls)


def test_analyst_profile_and_title_fit():
    p = jobs.parse_profile(
        "Data Analyst, entry level. Excel, SQL and Power BI. I cleaned sales reports."
    )
    assert "Sales" not in p["skills"]
    data = [
        ("Sales Analyst", "Excel sales"),
        ("Software Engineer", "SQL"),
        ("Data Analyst", "SQL Excel 5 years"),
        ("BI Reporting Intern", "Power BI Excel"),
        ("Junior Data Analyst", "SQL Excel Power BI"),
    ]
    items = [
        {"title": t, "detail": d, "url": f"https://example.org/{i}"}
        for i, (t, d) in enumerate(data)
    ]
    assert [r["title"] for r in jobs.rank(items, p, recommendations=True)] == [
        "Junior Data Analyst",
        "BI Reporting Intern",
    ]
    assert (
        "Sales"
        in jobs.parse_profile(
            "Sales Manager. Skills: Sales, Marketing, Communication."
        )["skills"]
    )


@pytest.mark.parametrize(
    "degree,description,match",
    [
        ("B.Tech", "Requires Bachelor of Technology or equivalent", True),
        ("B.E", "We want you to be creative", False),
        ("MSc", "M.Sc in data science", True),
        ("MCA", "Bachelor of Commerce", False),
        ("B.Com", "Minimum Bachelor's degree", True),
    ],
)
def test_degree_normalization(degree, description, match):
    assert jobs.qualification_overlap([degree], description) == match


def test_no_early_career_only_titles_for_experienced_profile():
    items = [
        {
            "title": "AI Trainee",
            "detail": "NLP RAG Python",
            "url": "https://example.org/trainee",
        },
        {
            "title": "AI Engineer",
            "detail": "Python",
            "url": "https://example.org/engineer",
        },
    ]
    profile = {
        "roles": ["AI Engineer"],
        "skills": ["NLP", "Python", "RAG"],
        "experience": "3 years",
    }
    assert [r["title"] for r in jobs.rank(items, profile, recommendations=True)] == [
        "AI Engineer"
    ]


def test_mcp_optional_role_query_is_read_only_and_deduplicated(monkeypatch):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(
        "exercise",
        host="api.alumnx.com",
        streamable_http_path="/mcp/test",
        stateless_http=True,
        json_response=True,
    )
    calls = []

    @server.tool()
    def search_jobs_by_resume(resumeText: str) -> dict:
        calls.append(("resume", resumeText))
        return {
            "jobs": [
                {
                    "title": "Hardware Engineer",
                    "skills": ["SQL"],
                    "url": "https://example.org/1",
                }
            ]
        }

    @server.tool()
    def search_jobs_by_keyword(keyword: str) -> dict:
        calls.append(("keyword", keyword))
        return {
            "jobs": [
                {
                    "title": "BI Analyst",
                    "skills": ["Power BI", "SQL"],
                    "url": "https://example.org/2",
                }
            ]
            * 2
        }

    transport = httpx.ASGITransport(app=server.streamable_http_app(), root_path="")
    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: real(transport=transport, **kwargs)
    )
    monkeypatch.setenv("ALUMNX_MCP_URL", "https://api.alumnx.com/mcp/test")

    async def run():
        async with server.session_manager.run():
            profile = jobs.parse_profile(
                "Fictional Person, Data Analyst, SQL, Power BI, Excel. Resume contact: demo@example.com"
            )
            return await jobs.search("", profile)

    matches, _ = asyncio.run(run())
    assert len(calls) == 2 and calls[1] == ("keyword", "Data Analyst")
    assert "demo@" not in calls[0][1] and "Fictional" not in calls[0][1]
    assert [m["title"] for m in matches] == ["BI Analyst"]


def test_gemini_rejection_cannot_use_unlisted_ids(monkeypatch, rag):
    async def fake(*args):
        return {"ids": ["untrusted"], "sentences": [1], "mood": "Happy"}

    monkeypatch.setattr(gemini, "structured", fake)
    usage = []
    assert asyncio.run(rag.answer("Who started Alumnx?", [], usage))[1] is None
    assert usage[-1]["model"] == "Local fallback"
    assert not provider._cache


def test_provider_usage_preserved_for_invalid_model_text(monkeypatch, rag):
    async def fake(*args):
        return {
            "usageMetadata": {"promptTokenCount": 20, "totalTokenCount": 31},
            "candidates": [{"content": {"parts": [{"text": "bad data"}]}}],
        }

    monkeypatch.setattr(provider, "request", fake)
    usage = []
    assert asyncio.run(rag.answer("Who founded Alumnx?", [], usage))[1] is None
    assert totals(usage)["input"] == 20
    assert totals(usage)["output"] == 11
    assert usage[-1]["model"] == "Local fallback"


def test_unscheduled_quota_error_pauses_all_operations(monkeypatch, rag):
    calls = transport(monkeypatch, [429])
    usage = []
    asyncio.run(gemini.structured({}, "Test", {}, "Test", usage))
    assert usage[-1]["name"] == "Gemini HTTP 429"
    asyncio.run(gemini.review_skills({"roles": [], "skills": ["SQL"]}, usage))
    assert usage[-1]["name"] == "Gemini temporarily unavailable"
    assert len(calls) == 1
