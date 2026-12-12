"""Summaries report the units and evidential limits of both archived studies."""

import json

from agent_reliability.analysis.release_checks import CLAUDE, CODEX
from agent_reliability.analysis.summarize import analyze, compute_metrics, render_summary
from agent_reliability.pricing import PriceTable
from agent_reliability.traces.store import load_episodes

from .conftest import ROOT


def _summary(run):
    path = ROOT / "results/runs" / run
    metrics, text = analyze(path)
    assert metrics == compute_metrics(load_episodes(path), PriceTable({}))
    assert "0/0" not in text and "None" not in text
    assert "never shown" not in text
    return text


def test_codex_distinguishes_coverage_model_evidence_and_overhead():
    text = _summary(CODEX)
    assert "36 recorded episodes" in text and "1 remained ungraded" in text
    assert "| chunked-r2 | — | — | — | protocol_failure |" in text
    assert "35/35 graded candidates" in text and "0/35 failed a hidden test" in text
    assert "77 recorded calls (42 coder, 35 reviewer) include 6 retries" in text
    assert "7 `malformed_output`" in text
    assert "requested `gpt-6-sol`" in text and "served model is unverified" in text
    assert "Claude CLI usage metadata reported `claude-sonnet-5`.\n" in text
    assert "Summed CLI elapsed time including retries was 547.443 s" in text
    assert "825.041 s" in text and "Run timestamps span 1,391 s" in text
    assert "1.507× the coding baseline for 2.507× total" in text
    assert "0.434× the coding baseline for 1.434× total" in text
    assert "coder not reported (0/42 calls priced)" in text
    assert "Reviewer sensitivity is undefined" in text
    assert "Revision effectiveness is unmeasured" in text
    assert "interval is degenerate" in text and "no useful upper bound" in text


def test_claude_distinguishes_flags_from_verdicts_and_revisions():
    text = _summary(CLAUDE)
    names = "`claude-haiku-4-5-20251001`, `claude-sonnet-5`"
    assert f"Claude CLI usage metadata reported {names}" in text
    assert "Codex" not in text and "degenerate" not in text
    assert "3/12 reviewed candidates" in text
    assert "| camel_to_snake-r0 | pass | pass | no flag |" in text
    assert "A 2/12, B 0/9, C 1/12" in text and "1 turned a hidden-test failure into a pass" in text
    assert "1.567× the coding baseline for 2.567× total" in text
    assert "flagged 2 of 2 reviewed candidates" in text


def test_ungraded_episode_has_no_implicit_grade_or_zero_denominator():
    path = ROOT / "results/runs" / CODEX
    ungraded = [e for e in load_episodes(path) if not e["visible"]]
    text = render_summary(json.loads((path / "run.json").read_text()),
                          compute_metrics(ungraded, PriceTable({})))
    assert "No candidates were graded" in text and "No candidates were reviewed" in text
    assert "no accepted candidates" in text and "not applicable (no calls)" in text
    assert "0/0" not in text and "None" not in text


def test_interrupted_batch_cannot_look_complete():
    metrics, text = analyze(ROOT / "results/runs/20261129T193937Z-99cc8e25-full")
    assert metrics["status"] == {"complete": 11}  # Retain the recorded label.
    assert "**Incomplete run.**" in text and "missing run finished_at" in text
    assert "| truncate_words-r0 | pass | pass | — | missing review |" in text
