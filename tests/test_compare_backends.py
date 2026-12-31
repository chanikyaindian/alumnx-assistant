"""Benchmark checks use synthetic observations and no network or databases."""

import json

import pytest

from scripts.compare_backends import ROOT, load_cases, metrics, report


def observation(n, version):
    return {
        "number": n,
        "version": version,
        "model": "fixture",
        "bank_sha256": "sample",
        "question": f"Question {n}",
        "passed": n != 2,
        "repeat": 1,
        "ms": n,
        "mode": "live",
        "evaluator": "Gemini",
        "fallback": [],
        "usage": {"input": 3, "output": 2, "cost": 0.0001},
    }


def test_metrics_keep_slow_outliers_and_use_nearest_rank():
    rows = [observation(i, "scale") for i in range(1, 21)]
    rows[-1]["ms"] = 1000
    result = metrics(rows)
    assert result["median_ms"] == 10.5
    assert result["p95_ms"] == 19
    assert result["mean_ms"] == 59.5
    assert result["passed"] == 19
    assert result["tokens"] == 100
    assert result["configured_usd"] == 0.002


def test_edge_bank_is_distinct_and_followups_are_paired():
    questions, fingerprint = load_cases(ROOT, True)
    original, original_fingerprint = load_cases(ROOT, False)
    assert len(questions) == 40 and len(original) == 70
    assert fingerprint != original_fingerprint
    assert sum(expected == "-" for _, expected, _ in questions) == 16
    assert [i for i, (group, _, _) in enumerate(questions) if group == "follow-up"] == [
        33,
        35,
        37,
        39,
    ]


def test_edge_report_uses_bank_size_and_rejects_mismatched_labels(tmp_path, capsys):
    rows = [
        dict(observation(i, v), bank_size=40, expected="fact")
        for i in range(1, 41)
        for v in ("main", "scale")
    ]
    path = tmp_path / "edge.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
    report(path)
    assert json.loads(capsys.readouterr().out)["live"]["main"]["requests"] == 40
    rows[-1]["expected"] = "-"
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
    with pytest.raises(ValueError, match="mismatched"):
        report(path)


def test_matched_usage_and_incomplete_runs(tmp_path, capsys):
    rows = [observation(n, v) for n in range(1, 71) for v in ("main", "scale")]
    rows[0].update(
        evaluator="Local classifier",
        fallback=["Gemini timeout"],
        usage={"input": 0, "output": 0, "cost": 0},
    )
    path = tmp_path / "observations.jsonl"

    def write(items):
        path.write_text("\n".join(json.dumps(r) for r in items), encoding="utf8")

    write(rows)
    report(path)
    result = json.loads(capsys.readouterr().out)
    assert result["live"]["main"]["fallback"] == 1
    assert result["live"]["scale"]["tokens"] == 350
    assert result["matched_gemini"]["main"]["tokens"] == 345
    assert result["matched_gemini"]["scale"]["tokens"] == 345
    for broken in [rows[:-1], rows + [rows[-1]], rows[:-2]]:
        write(broken)
        with pytest.raises(ValueError):
            report(path)
    rows[0]["question"] = "Different question"
    write(rows)
    with pytest.raises(ValueError, match="mismatched"):
        report(path)
