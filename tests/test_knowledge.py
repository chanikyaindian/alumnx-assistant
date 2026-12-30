"""Deterministic knowledge and conversation evaluation. No provider calls."""

import asyncio
from pathlib import Path

import pytest

from app import brain, main

CASES = [
    line.split("\t")
    for line in Path(__file__)
    .with_name("knowledge_cases.tsv")
    .read_text(encoding="utf8")
    .splitlines()
]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ALUMNX_MCP_URL", "")


@pytest.mark.parametrize("expected,q", CASES)
def test_evidence_contract(expected, q):
    result = asyncio.run(main.respond(q, []))
    if expected == "-":
        assert result["answer"] == brain.MISSING and not result["sources"], result[
            "topic"
        ]
    else:
        assert result["topic"] == expected
        assert result["sources"] == [brain.DOCS[expected]["source"]]


@pytest.mark.parametrize(
    "sequence",
    [
        [
            ("Tell me about mentorship", "mentorship"),
            ("When does it start?", ""),
            ("How much is it?", "mentorship"),
            ("How many seats?", "mentorship"),
        ],
        [
            ("What is the Accelerator?", "accelerator"),
            ("When does it start?", "schedule"),
            ("What about mentorship dates?", ""),
            ("How much does it cost?", "mentorship"),
            ("And the Accelerator?", "plans"),
        ],
        [
            ("When is the talent hunt?", "deadline"),
            ("What are the prizes?", "hunt"),
            ("When will results be announced?", "deadline"),
        ],
        [
            ("What is the Accelerator fee?", "plans"),
            ("How many seats?", ""),
            ("And the duration?", "schedule"),
        ],
        [
            ("Tell me about mentorship", "mentorship"),
            ("How long does it last?", ""),
            ("And the support duration?", "mentorsupport"),
            ("When does the Accelerator start?", "schedule"),
        ],
        [
            ("Who founded Alumnx?", "founder"),
            ("Where did he study?", "founder"),
            ("How old is he?", ""),
            ("Who is eligible for mentorship?", "mentorship"),
        ],
    ],
)
def test_sequence(sequence):
    history = []
    for q, expected in sequence:
        result = asyncio.run(main.respond(q, history))
        assert result["topic"] == expected, q
        history.append(result)


def test_unsupported_never_sent_to_gemini(monkeypatch):
    async def unexpected(*args):
        pytest.fail("Unsupported request reached the model")

    monkeypatch.setattr(brain, "generate", unexpected)
    for expected, q in CASES:
        if expected == "-":
            assert asyncio.run(main.respond(q, []))["category"] == "Unanswered", q


@pytest.mark.parametrize(
    "initial",
    [
        "Tell me about mentorship",
        "What is the Accelerator?",
        "What is the Talent Hunt?",
    ],
)
@pytest.mark.parametrize(
    "question,expected",
    [
        ("Who founded Alumnx?", "founder"),
        ("When was Alumnx founded?", "founder"),
        ("Who teaches the live classes?", "founder"),
        ("Who works at EPAM?", "stories"),
        ("How much is the robotics program?", ""),
        ("Who won the last world cup?", ""),
        ("When was Google founded?", ""),
        ("What's the price before tax?", "tax"),
    ],
)
def test_topic_switch(initial, question, expected):
    first = asyncio.run(main.respond(initial, []))
    assert first["topic"]
    assert asyncio.run(main.respond(question, [first]))["topic"] == expected
