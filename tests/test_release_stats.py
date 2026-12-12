"""Lock independent calculations to the public rows. No raw files or prices required."""

import json

import pytest

from agent_reliability.analysis.release_stats import paired_stats, study_stats

from .conftest import ROOT


def _read(run_id):
    data = ROOT / "results" / "runs" / run_id / "episodes.jsonl"
    rows = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        for call in row["calls"]:
            call.pop("raw_trace", None)
    return rows


@pytest.fixture
def claude():
    return _read("20260927T192610Z-26ffea4d")


@pytest.fixture
def codex():
    return _read("20261129T194549Z-99cc8e25-full")


def test_retry_accounting_and_denominators(codex):
    m = study_stats(codex)
    assert m["status"] == {"complete": 35, "protocol_failure": 1}
    assert m["calls"] == 77 and m["call_failures"] == {"malformed_output": 7}
    assert m["coder"] == {
        "first_attempts": 36, "first_ok": 30, "first_malformed": 6, "retried": 6,
        "recovered": 5, "ungraded": 1, "ungraded_ids": ["chunked-r2"],
        "unique_candidates": 31, "unique_prompts": 12,
    }
    assert m["tests"]["visible"]["tests"] == 105
    assert m["tests"]["hidden"]["tests"] == 223
    assert m["review"]["unique_prompts"] == 31
    assert m["review"]["verdicts"] == {"approve": 35}
    assert m["review"]["flagged"] == m["revision"]["triggered"] == 0
    for policy in "ABC":
        assert m["policies"][policy] == {
            "scheduled": 36, "accepted": 35, "hidden_pass": 35, "hidden_fail": 0,
        }


def test_overlapping_resource_groups_and_cli_costs(codex):
    m = study_stats(codex)
    assert m["roles"]["coder"] == {
        "calls": 42, "seconds": 547.443, "tokens": 703564, "calls_priced": 0, "cost_usd": None,
    }
    assert m["roles"]["reviewer"] == {
        "calls": 35, "seconds": 825.041, "tokens": 305094, "calls_priced": 35, "cost_usd": 1.01285,
    }
    for key, calls, seconds, tokens in [
        ("retry_calls", 6, 71.842, 104221),
        ("malformed_calls", 7, 114.270, 229761),
        ("ungraded_calls", 2, 27.856, 73023),
    ]:
        assert (m[key]["calls"], m[key]["seconds"], m[key]["tokens"]) == (calls, seconds, tokens)
    overhead = m["overhead"]
    assert overhead["extra_seconds_ratio"] == pytest.approx(825.041 / 547.443)
    assert overhead["total_seconds_ratio"] == pytest.approx(1372.484 / 547.443)
    assert overhead["extra_tokens_ratio"] == pytest.approx(305094 / 703564)
    assert overhead["total_tokens_ratio"] == pytest.approx(1008658 / 703564)
    assert m["complete_only"]["total_seconds_ratio"] == pytest.approx(1344.628 / 519.587)


def test_flags_derived_from_findings_and_revised_outcomes(claude):
    # Mutate only the redundant labels to detect accidental reliance on them.
    for row in claude:
        row["review"]["flagged"] = False
    m = study_stats(claude)
    review = m["review"]
    assert review["verdicts"]["request_changes"] == 4
    assert review["flagged"] == review["actionable"] == 3
    assert (review["confirmed"], review["unconfirmed"], review["missed"]) == (2, 1, 0)
    assert m["revision"] == {"triggered": 3, "completed": 3, "fixed": 1, "regressed": 0}
    assert m["tests"]["hidden"]["tests"] == 76
    assert m["tests"]["revised_hidden"]["tests"] == 20
    assert [(p["hidden_fail"], p["accepted"]) for p in m["policies"].values()] == [
        (2, 12), (0, 9), (1, 12),
    ]
    assert m["roles"]["reviewer"]["cost_usd"] == 0.5051412
    assert m["overhead"]["oversight_tokens"] == 135075
    assert m["overhead"]["total_seconds_ratio"] == pytest.approx(855.833 / 333.424)


def test_zero_events_are_distinct_from_zero_denominators(claude, codex):
    stats = study_stats(codex)
    assert json.loads(json.dumps(stats, allow_nan=False)) == stats
    assert study_stats(codex[::-1]) == stats
    u = stats["uncertainty"]
    assert u["sensitivity"] == {
        "events": 0, "n": 0, "rate": None, "exact_95": None, "zero_upper_95": None,
    }
    for key, n in [("flag", 35), ("hidden_fail", 35), ("r0_flag", 12), ("r0_hidden_fail", 12)]:
        assert u[key]["n"] == n
        assert u[key]["exact_95"] == pytest.approx([0, 1 - 0.025 ** (1 / n)])
        assert u[key]["zero_upper_95"] == pytest.approx(1 - 0.05 ** (1 / n))
    assert u["overhead_bootstrap"] == {
        "clusters": 12, "draws": 5000, "seed": 20260927,
        "extra_seconds_ratio_95": [0.824074743, 2.30242122],
    }
    c = study_stats(claude)["uncertainty"]
    assert c["hidden_fail"]["exact_95"] == pytest.approx([0.020862525, 0.484137749])
    assert c["sensitivity"]["exact_95"] == pytest.approx([0.025**0.5, 1.0])
    assert c["flag"]["zero_upper_95"] is None


def test_pair_by_task_and_reject_bad_inputs(claude, codex):
    assert paired_stats(claude, codex[::-1]) == {
        "tasks": 12, "matching_prompts": 12, "both_pass": 10, "both_fail": 0,
        "claude_only_pass": 0, "codex_only_pass": 2, "sign_p_two_sided": 0.5,
    }
    with pytest.raises(ValueError, match="Duplicate"):
        study_stats(claude + claude[:1])
    with pytest.raises(ValueError, match="exactly one run"):
        study_stats(claude + codex)
    with pytest.raises(ValueError, match="Unmatched"):
        paired_stats(claude, codex[1:])
    codex[0]["hidden"] = None
    with pytest.raises(ValueError, match="graded"):
        paired_stats(claude, codex)
