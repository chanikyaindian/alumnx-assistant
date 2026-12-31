"""Exercise the full question bank with the PDF index and controlled model output."""

import asyncio
from pathlib import Path

import pytest

from app.providers import gemini
from app.providers.common import model_text
from app.rag.pdf_rag import MAX_CHARS, MAX_PASSAGES, MISSING
from app.services.chat import respond

CASES = [
    line.split("\t")
    for line in (Path(__file__).parents[1] / "benchmarks" / "knowledge.tsv")
    .read_text(encoding="utf8")
    .splitlines()
]


@pytest.mark.parametrize("pages,question", CASES)
def test_pdf_contract(rag, monkeypatch, pages, question):
    # This tests packing and rendering. Only a real provider can measure answer quality.
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    calls = []

    async def select(payload, instructions, schema, *args):
        passages = payload["excerpts"]
        assert payload["question"] == question
        assert 0 < len(passages) <= MAX_PASSAGES
        assert sum(map(len, passages.values())) <= MAX_CHARS
        assert schema["ids"]["items"]["enum"] == list(passages)
        if pages == "-":
            return {"ids": [], "answer": "", "mood": "Neutral"}
        calls.append(passages["1"])
        return {"ids": ["1"], "answer": "See the cited passage.", "mood": "Neutral"}

    monkeypatch.setattr(gemini, "structured", select)
    result = asyncio.run(respond(question, [], evidence=rag))
    if pages == "-":
        assert result["answer"] == MISSING and not result["sources"]
    else:
        doc = rag.docs[result["topic"]]
        assert calls == [model_text(doc["cues"])]
        assert result["sources"] == [doc["source"]]


def test_no_new_page_misses(rag):
    """Compare against the measured PDF pack from dfc953c, before the refactor."""
    missing = []
    for pages, q in CASES:
        if pages == "-":
            continue
        keys, _, _ = rag.rank(q)
        returned = {str(rag.docs[k]["page"]) for k in rag.pack(keys)}
        if returned.isdisjoint(pages.split(",")):
            missing.append(q)
    baseline = {
        "I'm a fresher, can I apply?",
        "When is the next cohort?",
        "How do I become an FDE?",
        "How much is the Accelerator?",
        "Do I need to know coding?",
        "I am a beginner, is this right for me?",
        "Can you share the WhatsApp number?",
        "Do you have any upcoming batches?",
    }
    assert len(CASES) == 132
    assert set(missing) <= baseline, missing


@pytest.mark.parametrize(
    "initial",
    [
        "Tell me about mentorship",
        "What is the Accelerator?",
        "What is the Talent Hunt?",
    ],
)
@pytest.mark.parametrize(
    "question,needle",
    [
        ("Who founded Alumnx?", "Pochampally"),
        ("Who works at EPAM?", "EPAM"),
        ("Where did Vijender study?", "Guwahati"),
    ],
)
def test_topic_switch(rag, initial, question, needle):
    first = asyncio.run(respond(initial, [], evidence=rag))
    assert first["topic"]
    keys, _, _ = rag.rank(question, first)
    passages = rag.pack(keys, first)
    if needle not in str(passages):
        # dfc953c retrieves the biography but omits the education detail on this switch.
        assert (initial, question) == (
            "Tell me about mentorship",
            "Where did Vijender study?",
        )
        assert any(rag.docs[k]["page"] == 4 for k in passages)
