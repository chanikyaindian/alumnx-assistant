"""Offline checks of provider behavior, evidence controls and recommendation quality."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app import brain, jobs, main, provider
from scripts import benchmark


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
        value = {"ids": ["founder"], "sentences": [1], "mood": "Happy"}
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
def test_retry_and_zero_charge_cache(monkeypatch, code):
    calls = transport(monkeypatch, [code, 200], "1" if code == 429 else None)

    async def ask():
        return await brain.generate("Who founded Alumnx?", [], ["founder"], usage)

    usage = []
    result = asyncio.run(ask())
    assert result[0] == ("founder",) and len(calls) == 2
    assert usage[0]["model"] == "Retry"
    assert main.totals(usage) == {"input": 100, "output": 20, "cost": 0.000055}
    usage = []
    assert asyncio.run(ask()) == result
    assert len(calls) == 2 and usage[0]["model"] == "Local cache"
    assert main.totals(usage) == {"input": 0, "output": 0, "cost": 0}


@pytest.mark.parametrize(
    "codes,delay", [([429], "30"), ([400], None), ([401], None), ([503, 503], None)]
)
def test_no_retry_storm(monkeypatch, codes, delay):
    calls = transport(monkeypatch, codes, delay)
    usage = []
    assert asyncio.run(brain.generate("Founder?", [], ["founder"], usage)) is None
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


def test_private_history_never_cached(monkeypatch):
    calls = transport(monkeypatch, [200, 200])
    context = [
        {"question": "me@example.org", "answer": "Already asked", "topic": "founder"}
    ]
    for _ in range(2):
        asyncio.run(brain.generate("Who?", context, ["founder"], []))
    assert not provider._cache and len(calls) == 2
    assert all(b"me@example.org" not in c.content for c in calls)


def test_selection_cannot_add_new_text():
    doc = brain.DOCS["founder"]
    assert brain.render_answer([doc], ["founder"], [99]) == doc["answer"]
    assert (
        brain.render_answer([doc], ["founder"], [1])
        == doc["answer"].split(". ")[0] + "."
    )
    plans = brain.DOCS["plans"]
    assert brain.render_answer([plans], ["plans"], [1]) == plans["answer"]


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


def test_lookup_more_evidence():
    keys = brain.EVIDENCE.shortlist(
        "Compare the two course plans and prices", ["plans"]
    )
    assert 1 <= len(keys) <= 4 and keys[0] == "plans"
    assert all(k in brain.DOCS for k in keys)
    assert brain.EVIDENCE.shortlist("Who works at DataBeat?", ["stories"]) == [
        "stories"
    ]


def test_resume_locked_file(monkeypatch, tmp_path):
    out = tmp_path / "scores.json"
    item = {
        "live_requested": True,
        "fresh": True,
        "profiles": [],
        "started": "test",
        "questions": [{"question": "Example?"}],
    }
    real = type(out).replace
    events = []

    def locked(self, target):
        events.append(target)
        if len(events) < 3:
            raise PermissionError
        return real(self, target)

    monkeypatch.setattr(type(out), "replace", locked)
    monkeypatch.setattr(benchmark.time, "sleep", lambda v: None)
    benchmark.checkpoint(out, item)
    assert (
        len(events) == 3
        and benchmark.recover(out, [("group", "term", "Example?")]) == item
    )
    assert benchmark.recover(out, [("group", "term", "Different?")]) is None
    monkeypatch.setattr(
        type(out), "replace", lambda *args: (_ for _ in ()).throw(PermissionError())
    )
    item["complete"] = True
    benchmark.checkpoint(out, item)
    assert out.with_suffix(".backup").exists()
    assert benchmark.recover(out, [("group", "term", "Example?")]) is None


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


@pytest.mark.parametrize(
    "question,expected",
    [
        ("How much experience do I need for the Accelerator?", "accelerator"),
        ("How many senior leaders can join one mentorship cohort?", "mentorship"),
        ("How many people are on the mentorship waitlist?", ""),
        ("How many places are still available in mentorship?", ""),
        ("Does the Standard plan confer academic credit?", ""),
        ("What year was the company founded in?", "founder"),
        ("What is the main topic in week 6?", "week6"),
    ],
)
def test_subject_and_attribute(monkeypatch, question, expected):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert asyncio.run(main.respond(question, []))["topic"] == expected


def test_no_early_career_only_titles_for_experienced_profile():
    items = [
        {
            "title": "AI Trainee",
            "detail": "NLP RAG Python",
            "url": "https://example.org/trainee",
        },
        {"title": "AI Engineer", "detail": "Python", "url": "https://example.org/engineer"},
    ]
    profile = {
        "roles": ["AI Engineer"], "skills": ["NLP", "Python", "RAG"], "experience": "3 years"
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


def test_gemini_rejection_cannot_use_unlisted_ids(monkeypatch):
    async def fake(*args):
        return {"ids": ["untrusted"], "sentences": [1], "mood": "Happy"}

    monkeypatch.setattr(brain, "structured", fake)
    usage = []
    assert (
        asyncio.run(brain.generate("Who started Alumnx?", [], ["founder"], usage))
        is None
    )
    assert usage[-1]["model"] == "Local fallback"
    assert not provider._cache


def test_provider_usage_preserved_for_invalid_model_text(monkeypatch):
    async def fake(*args):
        return {
            "usageMetadata": {"promptTokenCount": 20, "totalTokenCount": 31},
            "candidates": [{"content": {"parts": [{"text": "bad data"}]}}],
        }

    monkeypatch.setattr(provider, "request", fake)
    usage = []
    assert (
        asyncio.run(brain.generate("Who founded Alumnx?", [], ["founder"], usage))
        is None
    )
    assert main.totals(usage)["input"] == 20
    assert main.totals(usage)["output"] == 11
    assert usage[-1]["model"] == "Local fallback"


@pytest.mark.parametrize(
    "key,required",
    [("curriculum", "LangChain"), ("tools", "Ragas"), ("accelerator", "programming")],
)
def test_sentence_selection_preserves_requirements_and_tool_lists(key, required):
    # A partial sentence selection can omit an entire second list of facts.
    answer = brain.render_answer([brain.DOCS[key]], [key], [1])
    assert required in answer
    assert answer == brain.DOCS[key]["answer"]


def test_unscheduled_quota_error_pauses_all_operations(monkeypatch):
    calls = transport(monkeypatch, [429])
    usage = []
    asyncio.run(brain.generate("Founder?", [], ["founder"], usage))
    assert usage[-1]["name"] == "Gemini HTTP 429"
    asyncio.run(brain.review_skills({"roles": [], "skills": ["SQL"]}, usage))
    assert usage[-1]["name"] == "Gemini temporarily unavailable"
    assert len(calls) == 1
