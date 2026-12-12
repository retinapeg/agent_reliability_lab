"""Public verification and corruption controls. These tests never launch real agents."""

import csv
import hashlib
import json
import shutil

import pytest

from agent_reliability.analysis import release, release_replay
from agent_reliability.analysis.protocol_checks import audit, completeness_problems
from agent_reliability.analysis.release_checks import (
    CLAUDE,
    CODEX,
    FRAGMENT,
    FRAGMENT_PROBLEMS,
    SMOKE,
    check_archived_metrics,
    check_inputs,
    check_run,
)
from agent_reliability.traces.store import load_episodes

from .conftest import ROOT


def _copy_public(tmp_path):
    # Copy only pinned blobs and derived artifacts. No Git state or private traces.
    src = ROOT / "results/release"
    shutil.copytree(src, tmp_path / "results/release")
    for line in (src / "inputs.sha256").read_text().splitlines():
        name = line.split("  ")[1]
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    return tmp_path


def test_clean_archive_no_git_no_subprocess_no_raw(tmp_path, monkeypatch):
    root = _copy_public(tmp_path)
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: pytest.fail("unexpected subprocess"))
    monkeypatch.setenv("AGENT_PRICING_FILE", str(tmp_path / "bad.toml"))
    (tmp_path / "bad.toml").write_text("invalid TOML")
    m = release.verify(root)
    assert m["codex"]["archived_overhead"]["oversight_cost"]["cost_usd"] == 1.012843
    assert m["claude"]["archived_overhead"]["oversight_list_cost_usd"] == 0.56925
    assert m["codex"]["roles"]["coder"]["cost_usd"] is None
    with pytest.raises(ValueError, match="Raw audit failed"):
        release.verify(root, raw=True)
    csv_path = root / "results/release/episodes.csv"
    original = csv_path.read_bytes()
    csv_path.write_text("stale")
    with pytest.raises(ValueError, match="artifact differs"):
        release.verify(root)
    release.verify(root, write=True)
    assert csv_path.read_bytes() == original


def test_public_ledger_and_evidence():
    directory = ROOT / "results/release"
    studies = json.loads((directory / "audit.json").read_text())
    rows = list(csv.DictReader((directory / "episodes.csv").read_text().splitlines()))
    assert len(rows) == len({(r["run_id"], r["episode_id"]) for r in rows}) == 48
    assert {r["run_id"] for r in rows} == {CLAUDE, CODEX}
    missing, = [r for r in rows if not r["hidden_pass"]]
    assert missing["episode_id"] == "chunked-r2" and missing["calls"] == "2"
    assert not missing["visible_pass"] and not missing["flagged"]
    assert missing["a_accept"] == missing["b_accept"] == missing["c_accept"] == "False"
    assert sum(int(r["calls"]) for r in rows if r["run_id"] == CODEX) == 77
    for label, commits, prompts in (("claude", 27, 27), ("codex", 70, 77)):
        audit_row = studies["runs"][label]
        assert audit_row["workspace_commits_matched"] == commits
        assert audit_row["calls"] == audit_row["prompts_matched"] == prompts
        assert audit_row["task_files"] == 60 and not audit_row["problems"]
        assert audit_row["hidden_only_names"] == 47
    pairs = studies["post_hoc_smoke_pairs"]
    same = [p for p in pairs if p["same_source"] and p["same_review_prompt"]]
    assert len(pairs) == 6 and len(same) == 4
    assert {p["episode_id"] for p in same if p["smoke_flag"] != p["november_flag"]} == {
        "median-r0", "median-r1", "median-r2"
    }


def test_receipts_bind_calls_and_grade_records():
    directory = ROOT / "results/release"
    receipts = json.loads((directory / "raw_audit.json").read_text())
    assert set(receipts) == {FRAGMENT, CODEX}
    for run_id, expected in ((FRAGMENT, 23), (CODEX, 77)):
        receipt = receipts[run_id]
        hashes = receipt["sha256_by_path"]
        episodes = load_episodes(ROOT / "results/runs" / run_id)
        assert hashes.keys() == {c["raw_trace"] for e in episodes for c in e["calls"]}
        assert len(hashes) == receipt["calls"] == receipt["distinct_sessions"] == expected
        manifest = "".join(f"{hashes[p]}  {p}\n" for p in sorted(hashes))
        assert hashlib.sha256(manifest.encode()).hexdigest() == receipt["manifest_sha256"]
        assert receipt["coder"]["served_model"] is None
    replay = json.loads((directory / "replay.json").read_text())
    assert replay["studies"]["codex"]["suite_records_matched"] == 70
    assert not replay["studies"]["codex"]["reproduced_failures"]
    assert len(replay["studies"]["claude"]["reproduced_failures"]) == 3
    assert replay["distinct_suite_executions"] + replay["identical_suite_results_reused"] == 100


def test_rejects_interruption_even_with_matching_attempts():
    report = audit(ROOT / "results/runs" / FRAGMENT, ROOT, check_raw=False)
    assert report["passed"] is False and report["problems"] == FRAGMENT_PROBLEMS
    assert report["prompts_reconstructed"] == 23 and report["raw_traces_missing"] is None
    episodes, info = check_run(ROOT, FRAGMENT)
    assert len(episodes) == 11 and info["reviewed"] == 10
    assert episodes[-1]["status"] == "complete"
    with pytest.raises(ValueError, match="only the two primary"):
        check_archived_metrics(ROOT, FRAGMENT, episodes)


def test_duplicate_row_or_missing_revision_fails_completeness():
    path = ROOT / "results/runs" / CLAUDE
    episodes = load_episodes(path)
    meta = json.loads((path / "run.json").read_text())
    duplicated = episodes[:-1] + episodes[:1]
    assert any("grid" in msg for msg in completeness_problems(meta, duplicated))
    episodes[-1]["revision"] = {"triggered": False}
    assert any("revision" in msg for msg in completeness_problems(meta, episodes))


@pytest.mark.parametrize("change,reason", [
    ("model", "model or CLI"), ("retry", "call order"), ("code", "source mismatch"),
    ("commit", "cannot reconstruct"), ("flag", "flag rule"), ("prompt", "reconstruct"),
    ("attempt", "attempt ledger"), ("schedule", "schedule order"), ("grade", "hidden grade"),
])
def test_release_detects_inconsistent_evidence(tmp_path, change, reason):
    root = _copy_public(tmp_path)
    run = root / "results/runs" / CODEX
    eps = load_episodes(run)
    first = eps[0]
    if change == "model":
        first["calls"][1]["models_used"] = ["claude-sonnet-5-unknown"]
    elif change == "retry":
        first["calls"][0]["attempt"] = 1
    elif change == "code":
        first["coder"]["code"] += "\n"
    elif change == "commit":
        first["coder"]["sha"] = "f" * 40
    elif change == "flag":
        first["review"]["flagged"] = True
    elif change == "prompt":
        first["calls"][0]["prompt_sha256"] = "0" * 64
    elif change == "attempt":
        first["started_at"] = eps[-1]["started_at"]
    elif change == "schedule":
        first["rep"] = 2
    else:
        first["hidden"]["passed"] = False
    (run / "episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eps))
    with pytest.raises(ValueError, match=reason):
        check_run(root, CODEX)
    with pytest.raises(ValueError, match="digest mismatch"):
        check_inputs(root)


def test_held_out_marker_even_if_prompt_hash_agrees(tmp_path, monkeypatch):
    from agent_reliability.analysis import protocol_checks as pc

    root = _copy_public(tmp_path)
    path = root / "results/runs" / CLAUDE
    eps = load_episodes(path)
    original = pc.build_coder_prompt
    marker = "test_multiple_spaces"
    monkeypatch.setattr(pc, "build_coder_prompt", lambda task: original(task) + marker)
    for e in eps:
        task = pc.Task(e["task_id"], root / "experiments/coding_cross_review/tasks" / e["task_id"])
        e["calls"][0]["prompt_sha256"] = pc.sha256_text(pc.build_coder_prompt(task))
    (path / "episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eps))
    report = audit(path, root, check_raw=False)
    assert report["prompts_reconstructed"] == 27
    assert any("truncate_words" in p and "hidden-test marker" in p for p in report["problems"])
    assert any("median" in p and "hidden-test marker" in p for p in report["problems"])


def test_replay_fails_before_execution_if_inputs_change(tmp_path, monkeypatch):
    root = _copy_public(tmp_path)
    monkeypatch.setattr(release_replay, "run_tests", lambda *a: pytest.fail("should not run"))
    (root / "results/runs" / SMOKE / "episodes.jsonl").write_text("")
    with pytest.raises(ValueError, match="digest mismatch"):
        release_replay.replay(root)


def test_replay_must_compare_test_counts_even_if_passed(monkeypatch):
    monkeypatch.setattr(release_replay, "run_tests", lambda *a: {"tests": 1, "passed": True})
    with pytest.raises(ValueError, match="tests differs"):
        release_replay.replay(ROOT)
