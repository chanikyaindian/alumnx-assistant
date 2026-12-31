"""Exercise spelling independently of hand-written examples and the live provider."""

import asyncio
import os

import pytest

from app import brain, main
from app.semantic import FILES, model_path


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ALUMNX_MCP_URL", "")


def ask(question):
    return asyncio.run(main.respond(question, []))


@pytest.mark.parametrize(
    "word",
    ["courses", "founder", "accelerator", "placement", "mentorship", "workshops", "schedule", "classes", "certificate", "curriculum", "interview", "weekend", "eligibility", "projects", "deadline", "fees", "programming"],
)
def test_adjacent_letter_swaps(word):
    for i in range(len(word) - 1):
        typo = word[:i] + word[i + 1] + word[i] + word[i + 2 :]
        assert brain.EVIDENCE.language.clean(typo) == word


@pytest.mark.parametrize(
    "question, topic",
    [
        ("show me all the progrms", "programs"),
        ("who is the foudner of alumnx", "founder"),
        ("mentroship fees", "mentorship"),
        ("how long is the acclerator", "schedule"),
        ("whats the shedule for clsses", "schedule"),
        ("tell me abt alumnx", "about"),
        ("how much do u charge", "programs"),
        ("when is the next bacth", "schedule"),
        ("where is your offce", "contact"),
        ("does the acclerator offer refnds", ""),
        ("what is the stippend", ""),
        ("any scholrship for the progrm", ""),
        ("do i get my cash back", ""),
    ],
)
def test_spelling_and_short_forms(question, topic):
    reply = ask(question)
    assert reply["question"] == question
    assert reply["topic"] == topic


@pytest.mark.parametrize(
    "question, topic",
    [
        ("who set this up", "founder"),
        ("what do you guys teach", "curriculum"),
        ("how do i get hold of you", "contact"),
        ("can you help me land a job", "placement"),
        ("what will i build", "projects"),
        ("do i have to be good at coding", "accelerator"),
        ("how much time should i put in daily", "schedule"),
    ],
)
def test_plain_language(question, topic):
    if os.getenv("SEMANTIC_SEARCH") == "0" or not all(
        (model_path() / f).exists() for f in FILES
    ):
        pytest.skip("Local MiniLM unavailable")
    assert ask(question)["topic"] == topic


def test_protected_text():
    text = "https://example.com/couces foudner@example.com 2027 FDE MCP GPT4"
    assert brain.EVIDENCE.language.clean(text) == text


@pytest.mark.parametrize(
    "ids, expected",
    [(None, ""), ([], ""), (["schedule"], "schedule"), (["founder"], "")],
)
def test_borderline_needs_confirmed_evidence(monkeypatch, ids, expected):
    def scores(question):
        return {key: 0.4 if key in {"schedule", "videos"} else 0 for key in brain.DOCS}

    async def check(payload, *args):
        assert set(payload["evidence"]) == {"schedule", "videos"}
        return None if ids is None else {"ids": ids, "mood": "Neutral"}

    monkeypatch.setattr(brain.EVIDENCE.semantic, "scores", scores)
    monkeypatch.setattr(brain, "structured", check)
    assert ask("How many weeks does it take?")["topic"] == expected
