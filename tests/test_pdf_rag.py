"""Small PDF contract fixtures, independent of the private source file."""

import asyncio
from types import SimpleNamespace

import pytest

from app import prompts
from app.providers import gemini, openai
from app.providers.common import stage
from app.rag.pdf_rag import MISSING, PDFRag, validated
from app.rag.pdf_source import load_docs, table_chunks
from app.services.chat import respond


def test_table_boundaries():
    compare = [["", "Basic", "Plus"], ["Review", "Yes", "No"], ["Support", "No", "Yes"]]
    assert list(table_chunks(compare)) == [
        "Review\nBasic — Yes\nPlus — No",
        "Support\nBasic — No\nPlus — Yes",
    ]
    row = ["Week\n2", "Science\nMarch 1–5", "Data", "Calculator\nSat: Lab"]
    (text,) = table_chunks([["Week", "Theme", "Topics", "Project"], row])
    assert "Week 2" in text and "Calculator\nSaturday — Lab" in text
    row[-1] = "Missing boundary"
    with pytest.raises(ValueError, match="Saturday"):
        list(table_chunks([["Week", "Theme", "Topics", "Project"], row]))


def test_manifest_requires_matching_bytes(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ALUMNX_OVERVIEW_PDF", "fixture.pdf")
    path = tmp_path / "fixture.pdf"
    with pytest.raises(RuntimeError, match="Missing overview"):
        load_docs()
    monkeypatch.setattr(
        "app.rag.pdf_source.parse_pdf", lambda data: {"id": data.decode()}
    )
    path.write_bytes(b"original")
    assert load_docs(build=True) == load_docs() == {"id": "original"}
    path.write_bytes(b"revised")
    with pytest.raises(RuntimeError, match="index_knowledge"):
        load_docs()


def test_unsupported_numbers_and_links():
    for text in ("Price is 450", "See https://example.org"):
        assert not validated(
            {"ids": ["1"], "answer": text, "mood": "Neutral"}, {"1": "Price is 150"}
        )


@pytest.fixture
def evidence(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    doc = {
        "page": 9,
        "title": "Workshops",
        "source": "Overview · p. 9 · Workshops",
        "answer": "Robotics lab every Friday.",
        "cues": "Workshops Robotics lab every Friday.",
        "category": "Events",
        "kind": "text",
    }
    return PDFRag(SimpleNamespace(docs={"unique": doc}, scores=lambda _: {}))


def test_lexical_outage_and_abstention(evidence):
    def ask(q):
        return asyncio.run(respond(q, [], evidence=evidence))

    assert "Robotics lab" in ask("Robotics workshops?")["answer"]
    assert ask("Workshop refund policy?")["answer"] == MISSING


@pytest.mark.parametrize("ids", [["1"], [], ["1", "42"], [None], "1"])
def test_bounded_selection(evidence, monkeypatch, ids):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")

    async def select(payload, prompt, schema, *args):
        assert prompt == prompts.PDF
        assert "example.org" not in str(payload)
        assert set(payload["excerpts"]) == {"1"}
        return {
            "ids": ids,
            "mood": "Neutral",
            "answer": "Robotics lab meets on Fridays.",
        }

    monkeypatch.setattr(gemini, "structured", select)
    turn = asyncio.run(
        respond("Robotics workshops? me@example.org", [], evidence=evidence)
    )
    assert "example.org" not in turn["answer"]
    if ids == ["1"]:
        assert "Robotics lab" in turn["answer"] and "p. 9" in turn["sources"][0]
    else:
        assert turn["answer"] == MISSING and not turn["sources"]


def test_model_first_with_original_wording_and_memory(evidence, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    calls = []

    async def answer(payload, *args):
        calls.append(payload)
        if "refund" in payload["question"]:
            return {"ids": [], "answer": "", "mood": "Neutral"}
        return {"ids": ["1"], "answer": "It runs on Fridays.", "mood": "Happy"}

    monkeypatch.setattr(gemini, "structured", answer)
    q = "Friday robotcis lab workshops?"
    first = asyncio.run(respond(q, [], evidence=evidence))
    assert first["answer"] == "It runs on Fridays."
    assert first["answer_mode"] == "Gemini" and calls[0]["question"] == q
    second = asyncio.run(respond("Workshop refund policy?", [first], evidence=evidence))
    assert calls[-1]["history"] == [[q, first["answer"]]]
    assert second["answer"] == MISSING and not second["sources"]


def test_pdf_cache_validates_context_and_evidence(evidence, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    calls = []

    async def select(*args):
        calls.append(1)
        return {"ids": ["1"], "mood": "Neutral", "answer": "Fridays."}

    monkeypatch.setattr(gemini, "structured", select)
    question = "When is the robotics lab?"
    first = asyncio.run(respond(question, [], evidence=evidence))
    repeat = asyncio.run(respond(question, [], evidence=evidence))
    assert repeat["answer"] == first["answer"]
    assert repeat["evaluator"] == "Gemini (cached)" and len(calls) == 1
    asyncio.run(respond(question, [first], evidence=evidence))
    evidence.docs["unique"]["cues"] += " Updated."
    evidence = PDFRag(evidence.semantic)
    asyncio.run(respond(question, [], evidence=evidence))
    assert len(calls) == 3


def test_concurrent_selection_uses_one_request(evidence, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    calls = []

    async def select(*args):
        calls.append(1)
        await asyncio.sleep(0.05)
        return {"ids": ["1"], "mood": "Neutral", "answer": "Fridays."}

    async def burst():
        return await asyncio.gather(
            *(
                respond("When is the robotics lab?", [], evidence=evidence)
                for _ in range(6)
            )
        )

    monkeypatch.setattr(gemini, "structured", select)
    turns = asyncio.run(burst())
    assert len(calls) == 1
    assert len({turn["answer"] for turn in turns}) == 1
    assert sum(turn["evaluator"] == "Gemini (cached)" for turn in turns) == 5


def test_informational_job_question_stays_in_knowledge_search():
    from app.services.routing import intent

    assert intent("How do I prepare for a job interview?", [], None) is None
    assert intent("Which jobs are available in Hyderabad?", [], None)[0] == "search"


def test_luna_contract_and_usage(monkeypatch, evidence):

    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("RAG_PROVIDER", "openai")
    calls = []

    async def generate(payload, prompt, schema, name, usage):
        assert prompt == prompts.PDF
        assert schema["ids"]["items"]["enum"] == ["1"]
        calls.append(payload)
        usage.append(stage(name, "gpt-6-luna", 50, 30, 0.000020))
        return {"answer": "Fridays.", "ids": ["1"], "mood": "Neutral"}

    monkeypatch.setattr(openai, "luna_answer", generate)
    for mode in ("GPT-6 Luna", "Cache"):
        turn = asyncio.run(respond("Robotics lab?", [], evidence=evidence))
        assert turn["answer_mode"] == mode
        assert turn["usage"]["input"] == (50 if mode != "Cache" else 0)
    assert len(calls) == 1


def test_production_skips_local_quota(monkeypatch):
    from app.providers import client as provider

    monkeypatch.setenv("ALUMNX_ENV", "production")
    monkeypatch.setattr(
        provider, "reserve", lambda *_: pytest.fail("development quota in production")
    )

    class Reply:
        def raise_for_status(self):
            return self

        status_code = 200

        def json(self):
            return {"ok": True}

    class Client:
        async def post(self, *args, **kwargs):
            return Reply()

    token = provider.transport.set(Client())
    try:
        result = asyncio.run(provider.request("fake", "fake", {}, [], stage, "test"))
        assert result == {"ok": True}
    finally:
        provider.transport.reset(token)


def test_openai_wire_contract(evidence, monkeypatch):
    import json

    import httpx

    from app.providers import client

    monkeypatch.setenv("RAG_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")

    def reply(request):
        data = json.loads(request.content)
        assert request.url.host == "api.openai.com"
        assert data["store"] is False
        assert data["instructions"] == prompts.PDF
        assert data["text"]["format"]["schema"]["additionalProperties"] is False
        assert json.loads(data["input"])["question"] == "Robotics workshops?"
        text = json.dumps({"answer": "Every Friday.", "ids": ["1"], "mood": "Neutral"})
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "usage": {"input_tokens": 50, "output_tokens": 30},
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            token = client.transport.set(http)
            try:
                return await respond("Robotics workshops?", [], evidence=evidence)
            finally:
                client.transport.reset(token)

    result = asyncio.run(run())
    assert result["answer"] == "Every Friday."
    assert result["usage"] == {"input": 50, "output": 30, "cost": 0.000020}
