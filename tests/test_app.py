import asyncio
import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp.server.fastmcp import FastMCP

from app import main
from app.database.storage import SQLiteStore, present
from app.services import jobs, sentiment
from app.services.chat import respond

CHAT = "/api/chat/" + "a" * 32
HEAD = {"x-alumnx": "1"}


@pytest.fixture
def client(tmp_path, rag):
    api = main.create_app()
    api.state.store = SQLiteStore(str(tmp_path / "test.db"))
    api.state.evidence = rag
    api.state.http_client = None
    return TestClient(api, headers=HEAD)


def test_chat(client):
    assert client.get("/").status_code == 200
    assert client.get("/.env").status_code == 404
    assert client.get("/api/health").json()["ok"]
    first = client.post(CHAT, content="Tell me about mentorship").json()
    assert "Mentorship" in first["subject"]
    returned = TestClient(client.app, headers=HEAD, cookies=client.cookies)
    assert (
        "₹1,25,000"
        in returned.post(CHAT, content="What does it cost?").json()["answer"]
    )
    assert len(returned.get(CHAT).json()) == 2
    rate = "/api/feedback/" + first["id"]
    other = TestClient(client.app, headers=HEAD)
    assert other.get(CHAT).json() == []
    assert other.put(rate, json={"value": "Happy"}).status_code == 404
    assert client.put(rate, json={"value": "wrong"}).status_code == 422
    for label in sentiment.LABELS:
        assert client.put(rate, json={"value": label}).status_code == 200
        data = client.get("/api/state").json()["chats"][0]
        assert data["human"] == {label: 1} and sum(data["ai"].values()) == 1
    assert client.put(rate, json={"value": None}).status_code == 200
    assert client.get("/api/admin").status_code == 403
    assert client.delete(CHAT).status_code == 200
    assert returned.get(CHAT).json() == []


def test_operator(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "test-access")
    client.post(CHAT, content="personal message")
    s = client.get("/api/admin", headers={"Authorization": "Bearer test-access"})
    assert s.status_code == 200 and "personal" not in s.text


def test_saved_upload_summary():
    group = {
        "title": "Match my résumé to jobs",
        "categories": {"Résumé": 2, "Resume": 1},
    }
    summary = present(group, "owner", "chat", False)
    assert summary["title"] == "Match my resume to jobs"
    assert summary["categories"] == {"Resume": 3}


def test_docx(client):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(
            "word/document.xml",
            '<w:document xmlns:w="urn:word"><w:p><w:r><w:t>Test Person test@example.org Python SQL B.Tech Data Engineer 2 years of experience</w:t></w:r></w:p></w:document>',
        )
    res = client.post(CHAT + "?ext=docx", content=b.getvalue())
    assert res.status_code == 200 and "test@example" not in res.text
    assert res.json()["question"] == "Match my resume to jobs"
    assert res.json()["category"] == "Resume"
    p = res.json()["profile"]
    assert (
        "Python" in p["skills"]
        and "B.Tech" in p["education"]
        and p["experience"] == "2 years"
    )
    assert client.post(CHAT, content="Show my skills").json()["profile"] == p
    assert client.post(CHAT + "?ext=pdf", content=b.getvalue()).status_code == 422
    assert client.post(CHAT + "?ext=doc", content=b"x" * 5300000).status_code == 413


def test_pdf(client):
    response = client.post(
        CHAT + "?ext=pdf", content=Path("docs/Sample-Resume.pdf").read_bytes()
    )
    assert response.status_code == 200
    assert "Python" in response.json()["profile"]["skills"]
    assert "example.org" not in response.text


def test_mcp(monkeypatch, rag):
    server = FastMCP(
        "test",
        host="api.alumnx.com",
        streamable_http_path="/mcp/test",
        stateless_http=True,
        json_response=True,
    )
    calls = []

    @server.tool()
    def search_jobs_by_keyword(keyword: str) -> dict:
        calls.append(keyword)
        return {
            "jobs": [{"jobTitle": "AI Engineer", "jobLink": "https://example.org/role"}]
        }

    @server.tool()
    def search_jobs_by_resume(resumeText: str) -> dict:
        calls.append(resumeText)
        return {
            "jobs": [
                {"title": "Senior Java Engineer", "url": "https://example.org/senior"},
                {
                    "title": "Data Intern",
                    "url": "https://example.org/data",
                    "skills": ["Python", "SQL"],
                },
            ]
        }

    transport = httpx.ASGITransport(app=server.streamable_http_app(), root_path="")
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )
    monkeypatch.setenv("ALUMNX_MCP_URL", "https://api.alumnx.com/mcp/test")

    async def test():
        async with server.session_manager.run():
            a = await respond("Find AI Engineer jobs", [], evidence=rag)
            b = await respond(
                "Match my résumé to jobs",
                [],
                {"skills": ["Python", "SQL"], "experience": "Internship"},
                evidence=rag,
            )
            assert a["jobs"][0]["title"] == "AI Engineer"
            assert b["jobs"][0]["title"] == "Data Intern"

    asyncio.run(test())
    assert calls[0] == "AI Engineer" and "SQL" in calls[1] and len(calls) == 2


def test_links_and_permissions():
    assert not jobs.rank(jobs.rows([{"title": "unsafe", "url": "javascript:alert(1)"}]))
    assert (
        len(
            jobs.rank(
                jobs.rows(
                    "1. AI Engineer\nhttps://example.org/a\n2. Other\nhttps://example.org/a"
                )
            )
        )
        == 1
    )
    with pytest.raises(ValueError):
        jobs.arguments({}, "unapproved", "")


def test_model(client, monkeypatch):
    def fake(req):
        return httpx.Response(
            200,
            json={
                "usageMetadata": {"promptTokenCount": 100, "totalTokenCount": 120},
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "ids": ["1"],
                                            "answer": "See the overview.",
                                            "mood": "Happy",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ],
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(fake), **kw),
    )
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("INPUT_USD_PER_MILLION", ".25")
    monkeypatch.setenv("OUTPUT_USD_PER_MILLION", "1.50")
    result = client.post(CHAT, content="Who is the founder?").json()
    assert result["usage"] == {"input": 100, "output": 20, "cost": 0.000055}
    assert result["sentiment"] == "Happy" and result["evaluator"] == "Gemini"
    second = client.post(CHAT, content="Which programs do you offer?").json()
    assert second["sources"] and second["answer_mode"] == "Gemini"
    assert client.get("/api/state").json()["chats"][0]["input"] == 200


@pytest.mark.parametrize(
    "q,m",
    [
        ("Thanks, this is helpful", "Happy"),
        ("This is not helpful", "Not happy"),
        ("What is the cost?", "Neutral"),
    ],
)
def test_sentiment(q, m):
    assert sentiment.sentiment(q, []) == m


@pytest.mark.parametrize(
    "q,m",
    [
        ("This is good", "Happy"),
        ("This is wrong", "Not happy"),
        ("Show me a job", "Neutral"),
        ("Thanks", "Happy"),
        ("What is the next batch?", "Neutral"),
        ("I am disappointed", "Not happy"),
    ],
)
def test_sentiment_regressions(q, m):
    assert sentiment.sentiment(q, []) == m


def test_markdown_response():
    text = "1. **Python Developer**\n- Company: Example\n- Location: Hyderabad\n- Apply: https://example.org/role"
    job = jobs.rank(jobs.rows(text))[0]
    assert (
        job["title"] == "Python Developer"
        and job["company"] == "Example"
        and job["location"] == "Hyderabad"
    )


def test_followup(client, monkeypatch):
    from app.providers import gemini

    calls = []

    async def reply(payload, *args):
        calls.append(payload)
        return {"ids": ["1"], "answer": "Vijender Pochampally", "mood": "Neutral"}

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(gemini, "structured", reply)
    first = client.post(CHAT, content="Who is the founder?").json()
    second = client.post(CHAT, content="Where did he study?").json()
    assert second["sources"] and calls[1]["history"] == [
        [first["question"], first["answer"]]
    ]
    assert "Guwahati" in str(calls[1]["excerpts"])


def test_invalid_job_link():
    assert not jobs.rank(jobs.rows({"title": "invalid", "url": "https://[invalid"}))


@pytest.mark.parametrize(
    "mode", ["valid", "invented", "timeout", "no-consent", "empty"]
)
def test_optional_review(client, monkeypatch, mode):
    calls = []

    def fake(req):
        payload = json.loads(json.loads(req.content)["contents"][0]["parts"][0]["text"])
        calls.append(payload)
        if mode == "timeout":
            raise TimeoutError
        priority = {
            "valid": ["SQL", "Python"],
            "invented": ["SQL", "Unknown skill"],
            "empty": [],
        }[mode]
        return httpx.Response(
            200,
            json={
                "usageMetadata": {"promptTokenCount": 50, "totalTokenCount": 60},
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps({"priority": priority})}]
                        }
                    }
                ],
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(fake), **kw),
    )
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr(
            "word/document.xml",
            '<w:document xmlns:w="urn:word"><w:p><w:r><w:t>Contact me at demo@example.org. I will be a Data Engineering Intern. Python SQL B.Tech 2 years experience</w:t></w:r></w:p></w:document>',
        )
    resp = client.post(
        CHAT + "?ext=docx" + ("" if mode == "no-consent" else "&review=true"),
        content=raw.getvalue(),
    ).json()
    profile = resp["profile"]
    assert profile["education"] == ["B.Tech"]
    if mode == "no-consent":
        assert not calls
    else:
        assert calls == [
            {"roles": ["Data Engineering Intern"], "skills": ["Python", "SQL"]}
        ]
    assert profile.get("priority") == (["SQL", "Python"] if mode == "valid" else None)
    assert client.post(CHAT, content="Show my skills").json()["profile"] == profile
    assert resp["usage"]["input"] == (0 if mode in ("timeout", "no-consent") else 50)
    if mode == "timeout":
        assert any(stage["name"] == "Gemini timeout" for stage in resp["stages"])


def test_priority_tiebreak():
    def listing(skill):
        return {
            "title": "Data Engineer",
            "detail": skill,
            "url": "https://alumnx.com/jobs/" + skill,
        }

    results = jobs.rank(
        [listing("Python"), listing("SQL")],
        {"skills": ["Python", "SQL"], "priority": ["SQL"]},
    )
    assert results[0]["url"].endswith("/SQL")
    assert "Priority skills: SQL" in results[0]["why"]


def test_operator_separate_browsers(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "operator-example")
    client.post(CHAT, content="private one")
    second = TestClient(client.app, headers=HEAD)
    second.post(CHAT, content="private two")
    assert (
        second.get(
            "/api/admin", headers={"Authorization": "Bearer invalid"}
        ).status_code
        == 403
    )
    summary = second.get(
        "/api/admin", headers={"Authorization": "Bearer operator-example"}
    )
    assert "private" not in summary.text and "a" * 32 not in summary.text
    assert len({x["id"] for x in summary.json()}) == 2
    assert [x["count"] for x in summary.json()] == [1, 1]
