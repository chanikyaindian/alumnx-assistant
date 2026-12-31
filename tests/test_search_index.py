"""No provider credentials or benchmark data are used in these fixtures."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.providers import gemini
from app.providers.common import model_text
from app.rag import search_index
from app.rag.pdf_rag import PDFRag, source_text
from scripts import enrich


def doc(title, answer):
    return {
        "title": title,
        "answer": answer,
        "cues": f"{title} {answer}",
        "kind": "text",
        "source": title,
        "category": "Topic",
    }


def test_source_contacts_do_not_enable_user_contact_passthrough():
    email = "hello@example.org"
    number = "+44 1234 567890"
    item = doc(
        "Directory", f"Office \u2014 {number}\nEmail \u2014 {email}\nPrivate {email}"
    )
    text = source_text(item)
    assert number in text and text.count(email) == 1 and "Private [redacted]" in text
    assert email not in model_text(item["cues"]) and number not in model_text(
        item["cues"]
    )


def test_generated_phrases_never_become_evidence(monkeypatch):
    docs = {
        "a": doc("Gardening", "Grow tomatoes."),
        "b": doc("Planting", "Water daily."),
    }
    index = SimpleNamespace(
        docs=docs,
        search=SimpleNamespace(name="generated"),
        label="test",
        views=lambda q: ({"a": 0.8}, {"b": 0.9}),
    )
    rag = PDFRag(index)
    question = "Gardening tips?"
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")

    async def select(payload, *args):
        assert payload["question"] == question
        assert set(payload["excerpts"].values()) == {d["cues"] for d in docs.values()}
        return {"ids": ["2"], "answer": "Water daily.", "mood": "Neutral"}

    monkeypatch.setattr(gemini, "structured", select)
    turn, _ = asyncio.run(rag.answer(question, [], []))
    assert turn["sources"] == ["Planting"]


def test_generated_index_reuse_and_invalidation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    docs = {"id": doc("Example", "First edition.")}
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setattr(enrich, "load_docs", lambda **kwargs: docs)
    calls = []

    async def generate(payload, instruction, schema, *args, **kwargs):
        calls.append(payload)
        assert instruction == search_index.PROMPT
        return {k: [f"example {n}" for n in range(search_index.COUNT)] for k in payload}

    monkeypatch.setattr(gemini, "structured", generate)
    for _ in range(2):
        asyncio.run(enrich.main())
    assert calls == [{"p0": docs["id"]["cues"]}]
    assert len(search_index.load(docs)["id"]) == search_index.COUNT
    assert search_index.load({"id": doc("Example", "Revised.")}) == {}
    path = tmp_path / "data/overview.search.json"
    data = json.loads(path.read_text())
    data["queries"]["unrecognized"] = ["invalid"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Invalid search expansions"):
        search_index.load(docs)


def test_standalone_candidate_survives_an_unrelated_history():
    docs = {
        "a": doc("Accounting", "Budgets and costs."),
        "b": doc("Travel", "Overseas permissions."),
    }

    def scores(q):
        if q.startswith("Accounting"):
            return {"a": 0.99}
        return {"b": 0.8}

    rag = PDFRag(SimpleNamespace(docs=docs, scores=scores))
    prior = {"topic": "a"}
    keys, _, _ = rag.rank("Can we cross the border?", prior)
    assert "b" in rag.pack(keys, prior)


def test_table_references_come_from_previous_answer():
    docs = {
        f"item{i}": {**doc("Schedule", f"Part {i} session details."), "kind": "table"}
        for i in range(1, 12)
    }

    def scores(q):
        return {"item10": 0.9, "item11": 0.8}

    rag = PDFRag(SimpleNamespace(docs=docs, scores=scores))
    previous = {"topic": "item10", "answer": "Review parts 2 and 8."}
    keys, _, _ = rag.rank("Which sessions are they?", previous)
    assert {"item2", "item8"} <= rag.pack(keys, previous).keys()


def test_calendar_spellings_are_equivalent():
    from app.rag.pdf_rag import terms

    assert list(terms("25 December")) == list(terms("25 Dec"))


@pytest.mark.parametrize(
    "q",
    [
        "Do internships qualify as experience?",
        "Are open-ended internships useful?",
        "Does a job require a self-recommendation?",
        "For graduates, are internships mandatory?",
        "When should I start planning a job change?",
    ],
)
def test_info_questions_do_not_trigger_external_search(q):
    from app.services.routing import intent

    assert intent(q, [], None) is None


def test_explicit_listing_request():
    from app.services.routing import intent

    assert intent("Can you find backend internships?", [], None)[0] == "search"


def test_plain_index_recall(rag, monkeypatch):
    from pathlib import Path

    lines = (
        (Path(__file__).parents[1] / "benchmarks/knowledge.tsv")
        .read_text(encoding="utf8")
        .splitlines()
    )
    monkeypatch.setattr(rag.semantic, "search", None)
    for line in lines:
        pages, q = line.split("\t")
        if pages == "-":
            continue
        keys, _, _ = rag.rank(q)
        assert {str(rag.docs[k]["page"]) for k in rag.pack(keys)} & set(
            pages.split(",")
        ), q


def test_time_format_and_quantity_validation():
    from app.rag.pdf_rag import validated

    evidence = {"1": "From 1 PM until 5 PM. Limited to 12 groups."}

    def supported(answer):
        return validated({"answer": answer, "mood": "Neutral", "ids": ["1"]}, evidence)

    assert supported("From 1:00 PM until 5:00 PM.")
    assert not supported("1:30 PM.")
    assert not supported("1200 groups.")
