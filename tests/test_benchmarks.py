import asyncio

import pytest

from app.rag.pdf_rag import MISSING
from benchmarks.run import cases, measure, metrics
from benchmarks.scoring import grade


def test_edge_bank():
    bank = cases()
    assert len(bank) == len({row[2] for row in bank}) == 40
    assert sum(row[0] == "follow-up" for row in bank) == 4


def test_grading():
    reply = {"answer": "costs 25 rupees", "sources": ["page 5"]}
    assert grade(reply, "25;rupees/inr")
    assert not grade(reply, "5")
    assert not grade({**reply, "sources": []}, "25")
    assert grade({"answer": MISSING, "category": "Unanswered", "sources": []}, "-")


def test_percentile_includes_outliers():
    rows = [
        {
            "match": True,
            "ms": v,
            "turn": {"usage": {"input": 1, "output": 2, "cost": 0.001}},
        }
        for v in [1] * 18 + [40, 8000]
    ]
    summary = metrics(rows)
    assert summary["p95_ms"] == 40
    assert summary["mean_ms"] == 402.9
    assert summary["cost"] == pytest.approx(0.02)


def test_offline_edge_regression(rag):
    rows = asyncio.run(measure(rag))
    summary = metrics(rows)
    assert summary["turns"] == 40
    assert summary["input"] == summary["output"] == summary["cost"] == 0
    # Baseline literal matches from the PDF backend before the package refactor.
    assert summary["literal_matches"] >= 23


def test_combined_banks_are_distinct():
    from benchmarks.run import BANKS

    questions = [q for bank in BANKS for _, _, q, *_ in cases(bank)]
    assert len(questions) == len(set(questions)) == 62
    for bank in BANKS:
        for i, (group, *_) in enumerate(cases(bank)):
            if group == "context":
                assert cases(bank)[i + 1][0] == "follow-up"
