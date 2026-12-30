"""Small PDF contract fixtures, independent of the private source file."""

import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("qdrant_client")

from app import brain, main, prompts
from app.pdf_rag import PDFRag, contextualize
from app.pdf_source import load_docs, table_chunks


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
    monkeypatch.setattr("app.pdf_source.parse_pdf", lambda data: {"id": data.decode()})
    path.write_bytes(b"original")
    assert load_docs(build=True) == load_docs() == {"id": "original"}
    path.write_bytes(b"revised")
    with pytest.raises(RuntimeError, match="index_knowledge"):
        load_docs()


def test_relative_week():
    previous = {"question": "What's scheduled in week five?"}
    assert contextualize("Three weeks before that?", previous).startswith("week 2 ")
    assert contextualize("One week after that?", previous).startswith("week 6 ")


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
        return asyncio.run(main.respond(q, [], evidence=evidence))

    assert "Robotics lab" in ask("Robotics workshops?")["answer"]
    assert ask("Workshop refund policy?")["answer"] == brain.MISSING


@pytest.mark.parametrize("ids", [["1"], [], ["1", "42"], [None], "1"])
def test_bounded_selection(evidence, monkeypatch, ids):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")

    async def select(payload, prompt, schema, *args):
        assert prompt == prompts.PDF
        assert "example.org" not in str(payload)
        assert set(payload["evidence"]) == {"1"}
        return {"ids": ids, "mood": "Neutral", "answer": "Invented answer"}

    monkeypatch.setattr(brain, "structured", select)
    turn = asyncio.run(
        main.respond("Robotics workshops? me@example.org", [], evidence=evidence)
    )
    assert "Invented" not in turn["answer"]
    if ids == ["1"]:
        assert "Robotics lab" in turn["answer"] and "p. 9" in turn["sources"][0]
    else:
        assert turn["answer"] == brain.MISSING and not turn["sources"]


def test_selective_verification(evidence, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    evidence.semantic.scores = lambda _: {"unique": 0.72}
    evidence.semantic.label = "test"

    async def unexpected(*args):
        pytest.fail("Confident answers and unsupported requests should stay local")

    monkeypatch.setattr(brain, "structured", unexpected)
    for q in ("Friday robotics lab workshops?", "Workshop refund policy?"):
        turn = asyncio.run(main.respond(q, [], evidence=evidence))
        assert turn["usage"]["input"] == 0
        assert bool(turn["sources"]) == ("lab" in q)
