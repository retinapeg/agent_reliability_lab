"""Synthetic private events paired with a public retry episode. No local traces required."""

import hashlib
import json
from pathlib import Path

import pytest

from agent_reliability.agents.cli_agent import ClaudeCliAgent, CodexCliAgent
from agent_reliability.analysis.release_raw import audit_raw

RUN = "20261129T194549Z-99cc8e25-full"
PRIVATE = "private-marker-do-not-publish"


def _coder(call, index):
    replies = [call["text"]] if not call["failure"] else [PRIVATE, "second message"]
    return {
        "argv": CodexCliAgent(call["model"]).argv(), "stderr": "",
        "events": [
            {"type": "thread.started", "thread_id": f"{PRIVATE}-{index}"},
            {"type": "turn.started"},
            *[{"type": "item.completed", "item": {"type": "agent_message", "id": i, "text": msg}}
              for i, msg in enumerate(replies)],
            {"type": "turn.completed", "usage": call["usage"]},
        ],
    }


def _reviewer(call):
    model = call["model"]
    u = call["usage"]
    billed = {model: {
        "inputTokens": u["input_tokens"], "outputTokens": u["output_tokens"],
        "cacheReadInputTokens": u["cache_read_input_tokens"],
        "cacheCreationInputTokens": u["cache_creation_input_tokens"],
        "cacheCreationEphemeral5mInputTokens": u["cache_creation"]["ephemeral_5m_input_tokens"],
        "cacheCreationEphemeral1hInputTokens": u["cache_creation"]["ephemeral_1h_input_tokens"],
        "costUSD": call["list_cost_usd"], "webSearchRequests": 0, "canonicalModel": model,
    }}
    events = [
        {"type": "system", "subtype": "init", "model": model, "tools": [], "mcp_servers": [],
         "additional_directories": [], "agents": [], "plugins": [PRIVATE], "skills": [],
         "claude_code_version": call["cli_version"]},
        {"type": "assistant", "request_id": PRIVATE, "parent_tool_use_id": None,
         "message": {"model": model, "content": [{"type": "text", "text": call["text"]}]}},
        {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
         "terminal_reason": "completed", "stop_reason": "end_turn", "result": call["text"],
         "usage": {**u, "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}},
         "total_cost_usd": call["list_cost_usd"], "duration_ms": 700, "duration_api_ms": 500,
         "modelUsage": billed, "model_usage_since_last_result": billed,
         "subagent_stats": {"spawned": 0}, "permission_denials": [], "safety_stops": []},
    ]
    return {"argv": ClaudeCliAgent(model).argv(), "stderr": "", "non_json_stdout": [],
            "events": [dict(e, session_id=PRIVATE) for e in events]}


@pytest.fixture
def example(tmp_path):
    public = Path(__file__).resolve().parents[1] / "results" / "runs" / RUN / "episodes.jsonl"
    rows = map(json.loads, public.read_text().splitlines())
    episode = next(e for e in rows if len(e["calls"]) == 3)
    run = tmp_path / RUN
    (run / "raw").mkdir(parents=True)
    files = [run / c["raw_trace"] for c in episode["calls"]]
    for i, (path, call) in enumerate(zip(files, episode["calls"])):
        raw = _coder(call, i) if call["role"] == "coder" else _reviewer(call)
        path.write_text(json.dumps(raw))
    return run, [episode], files


def test_receipt_is_deterministic_and_private(example):
    run, episodes, files = example
    receipt = audit_raw(run, episodes)
    assert receipt == audit_raw(run, episodes)
    assert receipt["calls"] == receipt["distinct_sessions"] == 3
    assert receipt["coder"]["multi_message_rejections"] == 1
    assert receipt["coder"]["served_model"] is None
    assert receipt["reviewer"]["duration_ms"] == 700
    assert receipt["reviewer"]["duration_api_ms"] == 500
    assert receipt["reviewer"]["extension_counts_min_max"]["plugins"] == [1, 1]
    assert PRIVATE not in json.dumps(receipt) and str(run) not in json.dumps(receipt)
    hashes = {f"raw/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}
    assert list(receipt["sha256_by_path"].items()) == list(hashes.items())
    manifest = "".join(f"{digest}  {path}\n" for path, digest in hashes.items())
    assert hashlib.sha256(manifest.encode()).hexdigest() == receipt["manifest_sha256"]


@pytest.mark.parametrize("index,location,value", [
    (0, ("argv", 0), PRIVATE),
    (0, ("events", 2, "item", "type"), "command_execution"),
    (0, ("events", 3, "item", "id"), 0),
    (0, ("events", -1, "usage", "input_tokens"), -1),
    (1, ("events", 0, "thread_id"), f"{PRIVATE}-0"),
    (1, ("events", 2, "item", "text"), PRIVATE),
    (2, ("events", 0, "tools"), [PRIVATE]),
    (2, ("events", 0, "mcp_servers"), [PRIVATE]),
    (2, ("events", 1, "message", "model"), PRIVATE),
    (2, ("events", 1, "message", "content", 0, "text"), PRIVATE),
    (2, ("events", 1, "session_id"), "mismatched"),
    (2, ("events", 2, "modelUsage"), {PRIVATE: {}}),
    (2, ("events", 2, "usage", "input_tokens"), 9999),
    (2, ("events", 2, "usage", "server_tool_use", "web_search_requests"), 1),
    (2, ("events", 2, "subagent_stats", "spawned"), 1),
    (2, ("events", 2, "total_cost_usd"), 42),
    (2, ("events", 2, "is_error"), True),
    (2, ("events", 2, "duration_api_ms"), float("nan")),
    (2, ("events", 2, "duration_api_ms"), 701),
])
def test_inconsistent_event_is_rejected_without_private_details(example, index, location, value):
    run, episodes, files = example
    path = files[index]
    obj = raw = json.loads(path.read_text())
    for key in location[:-1]:
        obj = obj[key]
    obj[location[-1]] = value
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError) as exc:
        audit_raw(run, episodes)
    assert PRIVATE not in str(exc.value) and str(run) not in str(exc.value)
    assert exc.value.__context__ is None


@pytest.mark.parametrize("field,value", [
    ("raw_trace", "../outside.json"), ("returncode", 1), ("returncode", False),
    ("failure", None), ("timed_out", True)
])
def test_inconsistent_record_is_rejected(example, field, value):
    run, episodes, _ = example
    episodes[0]["calls"][0][field] = value
    with pytest.raises(ValueError):
        audit_raw(run, episodes)


@pytest.mark.parametrize("problem", ["missing", "extra", "symlink", "directory_symlink", "invalid"])
def test_exact_regular_file_inventory(example, problem):
    run, episodes, files = example
    if problem == "extra":
        (run / "raw" / PRIVATE).write_text("{}")
    elif problem == "invalid":
        files[0].write_text('{"events": [], "events": []}')
    else:
        source = run / "raw" if problem == "directory_symlink" else files[0]
        moved = source.rename(run / PRIVATE)
        if problem != "missing":
            source.symlink_to(moved)
    with pytest.raises(ValueError):
        audit_raw(run, episodes)
