"""Offline reconciliation of the private November CLI streams with public call records.

The receipt identifies files by SHA-256. It contains neither event contents nor identifiers.
These streams record argv and parsed events, not stdin or independent process exit statuses.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from ..agents.cli_agent import ClaudeCliAgent, CodexCliAgent, summarize_claude_events
from ..environments.coding.environment import extract_solution
from ..reliability import failures
from ..review.reviewer import parse_review
from .protocol_checks import raw_trace_problems

_RUNS = {"20261129T193937Z-99cc8e25-full", "20261129T194549Z-99cc8e25-full"}
_CODER = CodexCliAgent("gpt-6-sol")
_REVIEWER = ClaudeCliAgent("claude-sonnet-5")


class _Mismatch(ValueError):
    """Only fixed, public error labels belong here."""


def _require(ok, label: str) -> None:
    if not ok:
        raise _Mismatch(label)


def _unique_keys(pairs):
    data = dict(pairs)
    _require(len(pairs) == len(data), "duplicate JSON keys")
    return data


def _bad_number(_):
    raise _Mismatch("non-finite JSON number")


def _inventory(run_dir, episodes):
    raw = run_dir / "raw"
    _require(run_dir.name in _RUNS and episodes, "unsupported run or no episodes")
    _require(not run_dir.is_symlink() and not raw.is_symlink() and raw.is_dir(), "raw directory")
    expected = {}
    for e in episodes:
        name = e["episode_id"]
        _require(e["run_id"] == run_dir.name and re.fullmatch(r"[a-z][a-z0-9_]*-r[0-9]+", name)
                 and name == f"{e['task_id']}-r{e['rep']}" and e["calls"], "episode identity")
        for index, call in enumerate(e["calls"]):
            role = call["role"]
            _require(role in ("coder", "reviewer"), "role")
            rel = f"raw/{name}-{index:02d}-{role}.json"
            _require(call["raw_trace"] == rel and rel not in expected, "raw trace reference")
            expected[rel] = (e, call)
    files = list(raw.iterdir())
    _require(all(not f.is_symlink() and f.is_file() for f in files)
             and {f"raw/{f.name}" for f in files} == expected.keys(), "raw file set")
    return expected


def _codex(events, call, episode):
    # November's JSON schema had no served-model field. The wrapper copied its request
    # into models_used even for rejected calls. Check the shape before making that claim.
    first, start, *items, end = events
    thread = first["thread_id"]
    usage = end["usage"]
    _require(first == {"type": "thread.started", "thread_id": thread}
             and start == {"type": "turn.started"}
             and end == {"type": "turn.completed", "usage": usage}
             and len(items) in (1, 2), "Codex turn")
    _require(set(usage) == {"input_tokens", "cached_input_tokens", "cache_write_input_tokens",
                           "output_tokens", "reasoning_output_tokens"}
             and all(type(n) is int and n >= 0 for n in usage.values())
             and usage["cached_input_tokens"] <= usage["input_tokens"]
             and usage["reasoning_output_tokens"] <= usage["output_tokens"]
             and usage == call["usage"] and call["list_cost_usd"] is None
             and call["cli_version"] is None, "Codex usage")
    messages = []
    for event in items:
        item = event["item"]
        _require(event == {"type": "item.completed", "item": item}
                 and set(item) == {"type", "text", "id"} and item["type"] == "agent_message"
                 and isinstance(item["text"], str) and item["text"], "Codex message")
        messages.append(item["text"])
    _require(len({e["item"]["id"] for e in items}) == len(items), "duplicate Codex item")
    if len(messages) == 2:
        _require(call["text"] is None and call["failure"] == failures.MALFORMED_OUTPUT,
                 "multi-message rejection")
    else:
        code = extract_solution(messages[0])
        _require(call["failure"] is None and messages[0] == call["text"]
                 and code and code == episode["coder"]["code"], "Codex solution")
    return thread, len(messages) == 2


def _all_zero(obj):
    if isinstance(obj, dict):
        return all(_all_zero(v) for v in obj.values())
    return type(obj) is int and obj == 0


def _claude(events, call, episode):
    init, = [e for e in events if e["type"] == "system" and e["subtype"] == "init"]
    result, = [e for e in events if e["type"] == "result"]
    assistants = [e for e in events if e["type"] == "assistant"]
    summary = summarize_claude_events(events)
    model = _REVIEWER.model
    _require(result is events[-1] and call["failure"] is None and result["num_turns"] == 1
             and result["is_error"] is False
             and result["stop_reason"] == "end_turn" and result["terminal_reason"] == "completed"
             and not failures.classify_claude_call(0, False, result, "")
             and not failures.claude_control_violations(summary, model)
             and not raw_trace_problems(events), "Claude result or control violation")
    _require(all(e["type"] in ("assistant", "result", "rate_limit_event")
                 or (e["type"] == "system" and e["subtype"] in
                     ("init", "ui_invalidate", "thinking_tokens")) for e in events)
             and init["tools"] == init["mcp_servers"] == init["additional_directories"] == []
             and result["subagent_stats"]["spawned"] == 0 and _all_zero(result["subagent_stats"])
             and not result["permission_denials"] and not result["safety_stops"]
             and result["usage"]["server_tool_use"] == {
                 "web_search_requests": 0, "web_fetch_requests": 0}, "Claude tools or agents")
    session = init["session_id"]
    request, = {a["request_id"] for a in assistants}
    _require(events.index(init) < events.index(assistants[0]) and isinstance(request, str)
             and all(e["session_id"] == session for e in events)
             and all(a["parent_tool_use_id"] is None and a["message"]["model"] == model
                     for a in assistants), "Claude session or assistant")
    blocks = [b for a in assistants for b in a["message"]["content"]]
    _require([b["type"] for b in blocks] in (["text"], ["thinking", "text"])
             and blocks[-1]["text"] == result["result"] == call["text"], "Claude response")
    parsed = parse_review(call["text"])
    review = episode["review"]
    _require(review["performed"] and parsed.verdict == review["verdict"]
             and [vars(f) for f in parsed.findings] == review["findings"], "review content")
    billed = result["modelUsage"][model]
    _require(summary["models_used"] == [model]
             and billed["canonicalModel"] == init["model"] == model
             and summary["cli_version"] == call["cli_version"]
             and result["model_usage_since_last_result"] == result["modelUsage"]
             and billed["webSearchRequests"] == 0, "Claude model evidence")
    usage = summary["usage"]
    split = usage["cache_creation"]
    _require(usage == call["usage"]
             and billed["costUSD"] == summary["cost"] == call["list_cost_usd"]
             and billed["inputTokens"] == usage["input_tokens"]
             and billed["outputTokens"] == usage["output_tokens"]
             and billed["cacheReadInputTokens"] == usage["cache_read_input_tokens"]
             and billed["cacheCreationInputTokens"] == usage["cache_creation_input_tokens"]
             and billed["cacheCreationEphemeral5mInputTokens"] == split["ephemeral_5m_input_tokens"]
             and billed["cacheCreationEphemeral1hInputTokens"] == split["ephemeral_1h_input_tokens"]
             and sum(split.values()) == usage["cache_creation_input_tokens"], "Claude cost/usage")
    _require(type(result["duration_ms"]) is int and type(result["duration_api_ms"]) is int
             and 0 <= result["duration_api_ms"] <= result["duration_ms"]
             and result["duration_ms"] <= call["elapsed_s"] * 1000, "Claude duration")
    return session, request, init, result


def _audit(run_dir, episodes):
    expected = _inventory(run_dir, episodes)
    hashes = {}
    sessions, requests = set(), set()
    extensions = {k: [] for k in ("agents", "skills", "plugins")}
    coder_calls = rejected = duration = api_duration = 0
    tools = servers = spawned = 0
    for rel, (episode, call) in sorted(expected.items()):
        data = (run_dir / rel).read_bytes()
        raw = json.loads(data, object_pairs_hook=_unique_keys, parse_constant=_bad_number)
        hashes[rel] = hashlib.sha256(data).hexdigest()
        coder = call["role"] == "coder"
        agent = _CODER if coder else _REVIEWER
        fields = {"argv", "events", "stderr"} if coder else {
            "argv", "events", "stderr", "non_json_stdout"}
        _require(set(raw) == fields, "CLI envelope")
        _require(raw["argv"] == agent.argv() and call["provider"] == agent.provider
                 and call["model"] == agent.model and call["models_used"] == [agent.model],
                 "CLI arguments or model")
        _require(raw["stderr"] == "" and call["stderr_head"] is None
                 and type(call["returncode"]) is int and call["returncode"] == 0
                 and call["timed_out"] is False
                 and call["violations"] == []
                 and call["failure_kind"] == failures.failure_kind(call["failure"]),
                 "CLI status")
        if coder:
            session, multiple = _codex(raw["events"], call, episode)
            coder_calls += 1
            rejected += multiple
        else:
            _require(raw["non_json_stdout"] == [], "Claude stdout")
            session, request, init, result = _claude(raw["events"], call, episode)
            _require(request and request not in requests, "reused Claude request")
            requests.add(request)
            for key, sizes in extensions.items():
                _require(isinstance(init[key], list), "Claude extension metadata")
                sizes.append(len(init[key]))
            duration += result["duration_ms"]
            api_duration += result["duration_api_ms"]
            tools += len(init["tools"])
            servers += len(init["mcp_servers"])
            spawned += result["subagent_stats"]["spawned"]
        _require(isinstance(session, str) and session and session not in sessions,
                 "missing or reused session")
        sessions.add(session)
    _require(coder_calls and requests, "missing role")
    manifest = "".join(f"{digest}  {rel}\n" for rel, digest in hashes.items())
    return {
        "run_id": run_dir.name, "calls": len(hashes), "distinct_sessions": len(sessions),
        "sha256_by_path": hashes, "manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        "coder": {"calls": coder_calls, "requested_model": _CODER.model,
                  "reasoning_effort": _CODER.reasoning_effort, "served_model": None,
                  "multi_message_rejections": rejected},
        "reviewer": {"calls": len(requests), "reported_model": _REVIEWER.model,
                     "duration_ms": duration, "duration_api_ms": api_duration,
                     "extension_counts_min_max": {
                         k: [min(v), max(v)] for k, v in extensions.items()},
                     "tools_at_init": tools, "mcp_servers_at_init": servers,
                     "subagents_spawned": spawned},
    }


def audit_raw(run_dir: Path, episodes: list[dict]) -> dict:
    """Return a public receipt or fail closed without disclosing private event data."""
    try:
        return _audit(run_dir, episodes)
    except _Mismatch as exc:
        label = str(exc)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ArithmeticError,
            RecursionError):
        label = "missing or malformed evidence"
    # Outside the except blocks so even the exception context omits private values.
    raise ValueError(f"Raw audit failed ({label})")
