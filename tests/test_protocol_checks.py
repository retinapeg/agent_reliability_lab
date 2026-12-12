import json
import shutil

import pytest

from agent_reliability.analysis.protocol_checks import audit, raw_trace_problems
from agent_reliability.traces.store import load_episodes

from .conftest import ROOT

RESULT = {"type": "result", "modelUsage": {"claude-sonnet-5": {}},
          "usage": {"server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}}}


def test_zero_usage_counter_is_clean():
    init = {"type": "system", "subtype": "init", "tools": [], "mcp_servers": []}
    assert raw_trace_problems([init, RESULT]) == []


def test_detects_server_tool_advisor_and_second_model():
    used = dict(RESULT, usage={"server_tool_use": {"web_search_requests": 1}},
                modelUsage={"claude-sonnet-5": {}, "claude-fable-5-1": {}})
    advisor = {"type": "assistant", "message": {"content": [{"type": "advisor_tool_result"}]}}
    tool = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}
    problems = raw_trace_problems([advisor, tool, used])
    assert any("advisor_tool_result block" in p for p in problems)
    assert any("tool_use block" in p for p in problems)
    assert any("non-zero server tool usage" in p for p in problems)
    assert any("modelUsage has" in p for p in problems)


@pytest.fixture
def smoke(tmp_path):
    # The public October subset covers both providers and a triggered revision.
    saved = ROOT / "results/runs/20261003T211124Z-99cc8e25-codex-smoke"
    for name in ("run.json", "attempts.jsonl", "episodes.jsonl"):
        shutil.copyfile(saved / name, tmp_path / name)
    report = audit(tmp_path, ROOT)
    assert report["passed"] and report["raw_traces_missing"] == report["calls"] == 15
    return load_episodes(tmp_path)


@pytest.mark.parametrize("change,reason", [
    ("reviewer", "required review"),
    ("reviser", "required revision"),
    ("run_id", "inconsistent run"),
    ("rep", "repetition"),
    ("visible", "without verification"),
    ("hidden", "without verification"),
    ("revision_hidden", "required revision"),
    ("revision_visible", "required revision"),
    ("revision_code", "required revision"),
    ("model", "models_used"),
    ("trace", "invalid raw trace reference"),
])
def test_complete_label_does_not_override_bad_evidence(tmp_path, smoke, change, reason):
    row = next(e for e in smoke if e["revision"]["triggered"])
    if change in ("reviewer", "reviser"):
        row["calls"] = [c for c in row["calls"] if c["role"] != change]
    elif change == "run_id":
        row["run_id"] = "other-run"
    elif change == "rep":
        row["rep"] += 1
    elif change in ("visible", "hidden"):
        row[change]["tests"] = 0
    elif change == "revision_code":
        row["revision"].pop("code")
    elif change.startswith("revision_"):
        row["revision"][change.removeprefix("revision_")]["tests"] = 0
    elif change == "model":
        row["calls"][1]["models_used"] = ["claude-sonnet-5-5"]
    else:
        row["calls"][0]["raw_trace"] = "../unrelated.json"
    (tmp_path / "episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in smoke))
    report = audit(tmp_path, ROOT)
    assert not report["passed"]
    assert any(reason in msg for msg in report["problems"])


@pytest.mark.parametrize("role,events,reason", [
    ("reviewer", [], "one Claude result"),
    ("reviewer", [RESULT, RESULT], "one Claude result"),
    ("reviewer", [dict(RESULT, modelUsage={"claude-sonnet-5-5": {}})], "modelUsage"),
    ("coder", [{"type": "item.completed", "item": {"type": "command_execution"}},
               {"type": "turn.completed"}], "Codex"),
])
def test_available_streams_must_meet_provider_controls(tmp_path, smoke, role, events, reason):
    call = next(c for c in smoke[0]["calls"] if c["role"] == role)
    (tmp_path / "raw").mkdir()
    (tmp_path / call["raw_trace"]).write_text(json.dumps({"events": events}))
    report = audit(tmp_path, ROOT)
    assert not report["passed"] and report["raw_traces_missing"] == 14
    assert any(reason in msg for msg in report["problems"])
    public = audit(tmp_path, ROOT, check_raw=False)
    assert public["passed"] and public["raw_traces_missing"] is None


@pytest.mark.parametrize("change,reason", [
    ("no_calls", "initial coder call"),
    ("no_result", "without verification"),
    ("flag_removed", "flag disagrees"),
    ("wrong_request", "differs from config"),
])
def test_missing_or_inconsistent_stages(tmp_path, smoke, change, reason):
    row = next(e for e in smoke if e["revision"]["triggered"])
    if change == "no_calls":
        row.update(status="protocol_failure", calls=[])
    elif change == "no_result":
        row["hidden"].pop("passed")
    elif change == "flag_removed":
        row["review"]["flagged"] = False
    else:
        row["calls"][0]["model"] = "wrong"
    (tmp_path / "episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in smoke))
    report = audit(tmp_path, ROOT, check_raw=False)
    assert not report["passed"]
    assert any(reason in msg for msg in report["problems"])
