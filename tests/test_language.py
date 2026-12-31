"""Check source-derived typo variants and unchanged model inputs."""

import asyncio

import pytest

from app.providers import gemini
from app.rag.language import QueryLanguage


@pytest.mark.parametrize(
    "word",
    [
        "courses",
        "founder",
        "accelerator",
        "placement",
        "mentorship",
        "workshops",
        "schedule",
        "classes",
        "certificate",
        "curriculum",
        "interview",
        "weekend",
        "eligibility",
        "projects",
        "deadline",
        "fees",
        "programming",
    ],
)
def test_adjacent_letter_swaps(word):
    language = QueryLanguage({"example": {"cues": word}})
    for i in range(len(word) - 1):
        typo = word[:i] + word[i + 1] + word[i] + word[i + 2 :]
        assert language.correct(typo) == word


def test_ambiguous_word_stays_unchanged():
    language = QueryLanguage({"example": {"cues": "robot rotor"}})
    assert language.correct("rotot") == "rotot"


@pytest.mark.parametrize(
    "question",
    [
        "show me all the progrms",
        "who is the foudner of alumnx",
        "mentroship fees",
        "how long is the acclerator",
        "whats the shedule for clsses",
        "tell me abt alumnx",
        "how much do u charge",
        "when is the next bacth",
        "where is your offce",
        "does the acclerator offer refnds",
        "what is the stippend",
        "any scholrship for the progrm",
        "do i get my cash back",
    ],
)
def test_spelling_and_short_forms(question, rag, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    calls = []

    async def select(payload, *args):
        calls.append(payload)
        return {"ids": [], "answer": "", "mood": "Neutral"}

    monkeypatch.setattr(gemini, "structured", select)
    result, _ = asyncio.run(rag.answer(question, [], []))
    assert calls[0]["question"] == question
    assert result["category"] == "Unanswered"
