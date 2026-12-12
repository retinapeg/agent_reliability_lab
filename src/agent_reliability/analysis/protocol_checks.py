"""Post-hoc protocol audit of one run directory. Never calls a model.

Checks, per episode and per call:
  1. prompt reconstruction: every coder/reviewer/reviser prompt is rebuilt from the recorded inputs
     with the same prompt builders; its SHA-256 must equal the recorded `prompt_sha256`. A match
     binds the recorded harness input, without attesting provider-side context.
  2. hidden-test markers: check the hidden filename, full file, hidden-only test names
     and recorded failing identifiers. This cannot rule out semantic leakage.
  3. controls: compare recorded model metadata and screen available events for tool use.
     Missing streams are counted. Codex model metadata is a request, not a serving record.
  4. freeze: task files and config hash match what `run.json` recorded at the start of the run.
  5. run directory: match attempts, planned repetitions and required stages.

Usage: python -m agent_reliability.analysis.protocol_checks [--check-only] results/runs/<run_id>
Use analysis.release for archive integrity, retry, cost, source and private event reconciliation.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from ..environments.coding.environment import HIDDEN, VISIBLE, Task, load_tasks
from ..reliability.failures import classify_codex_events
from ..review.reviewer import Finding, FlagRule, build_review_prompt, build_revision_prompt
from ..runners.cross_review import TOOLS, build_agent_prompt, build_coder_prompt
from ..traces.store import load_episodes, sha256_text


def _hidden_markers(tasks_dir: Path) -> tuple[dict[str, set[str]], int]:
    """Scan across tasks too. Names shared with visible tests are ambiguous."""
    hidden_names, visible_names = set(), set()
    markers = {HIDDEN, "test_hidden"}
    local = {}
    for task in load_tasks(tasks_dir):
        suite = (task.root / HIDDEN).read_text()
        markers.add(suite.strip())
        hidden = set(re.findall(r"def (test_\w+)", suite))
        visible = set(re.findall(r"def (test_\w+)", (task.root / VISIBLE).read_text()))
        local[task.task_id] = hidden - visible
        hidden_names.update(hidden)
        visible_names.update(visible)
    exclusive = hidden_names - visible_names
    return {t: names | markers | exclusive for t, names in local.items()}, len(exclusive)


def _walk(obj, path=""):
    """Yield (path, key, value) for every dict entry in a nested JSON value."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path, k, v
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")


def raw_trace_problems(events: list[dict], models: list[str] | None = None) -> list[str]:
    """Structural checks on one Claude CLI event stream.

    Structural, not substring: the result event always carries a usage counter named
    `server_tool_use` ({"web_search_requests": 0, ...}); a non-zero counter is a violation, the key
    itself is not.
    """
    out = []
    if sum(e.get("type") == "result" for e in events) != 1:
        out.append("expected one Claude result")
    for i, ev in enumerate(events):
        if (ev.get("type") == "system" and ev.get("subtype") == "init"
                and (ev.get("tools") or ev.get("mcp_servers"))):
            out.append("tools/MCP present at init")
        for path, key, value in _walk(ev, f"events[{i}]"):
            if key == "type" and value in ("tool_use", "server_tool_use", "advisor_tool_result"):
                out.append(f"{value} block at {path}")
            if "advisor" in key.lower() or (key == "type" and "advisor" in str(value).lower()):
                out.append(f"advisor marker at {path}/{key}")
            if key == "server_tool_use" and isinstance(value, dict) and any(value.values()):
                out.append(f"non-zero server tool usage at {path}: {value}")
        if ev.get("type") == "result":
            used = sorted(ev.get("modelUsage") or {})
            if len(used) != 1 or (models is not None and used != models):
                out.append(f"modelUsage has {len(used)} models or differs from the call record")
    return out


def completeness_problems(meta: dict, episodes: list[dict]) -> list[str]:
    """An interrupted runner can append a partial row labelled complete in finally."""
    def verified(block):
        return all((block.get(k) or {}).get("tests", 0) > 0
                   and isinstance(block[k].get("passed"), bool) for k in ("visible", "hidden"))

    problems = []
    if "started_at" in meta and not meta.get("finished_at"):
        problems.append("missing run finished_at")
    planned = sorted(f"{task}-r{rep}" for task in meta["tasks"]
                     for rep in range(meta["config"].get("repetitions", 1)))
    if sorted(e["episode_id"] for e in episodes) != planned:
        problems.append("episodes do not cover the planned task and repetition grid")
    for e in episodes:
        if e["run_id"] != meta["run_id"] or e["episode_id"] != f"{e['task_id']}-r{e['rep']}":
            problems.append(f"{e['episode_id']}: inconsistent run, task or repetition")
        if not e["calls"] or e["calls"][0]["role"] != "coder":
            problems.append(f"{e['episode_id']}: missing initial coder call")
        if e["status"] != "complete":
            continue
        review = e["review"] or {}
        revision = e["revision"] or {}
        roles = {c["role"] for c in e["calls"] if c["failure"] is None}
        if "coder" not in roles or not (e["coder"] or {}).get("code") or not verified(e):
            problems.append(f"{e['episode_id']}: complete without verification")
        elif e["visible"]["passed"] and not (review.get("performed") and "reviewer" in roles):
            problems.append(f"{e['episode_id']}: complete without required review")
        elif (review.get("flagged") and meta["config"].get("revision", True)
              and not ("reviser" in roles and revision.get("triggered") and revision.get("code")
                       and verified(revision))):
            problems.append(f"{e['episode_id']}: complete without required revision")
    return problems


def audit(run_dir: Path, root: Path, *, check_raw: bool = True) -> dict:
    meta = json.loads((run_dir / "run.json").read_text())
    cfg = meta["config"]
    rule = FlagRule(tuple(cfg["flag_rule"]["severities"]), cfg["flag_rule"]["min_confidence"])
    expected_model = {"coder": cfg["coder"]["model"], "reviser": cfg["coder"]["model"],
                      "reviewer": cfg["reviewer"]["model"]}
    episodes = load_episodes(run_dir)
    problems = completeness_problems(meta, episodes)
    n_prompts = n_calls = raw_missing = 0
    markers, name_count = _hidden_markers(root / cfg["tasks_dir"])

    for e in episodes:
        task = Task(e["task_id"], root / cfg["tasks_dir"] / e["task_id"])
        forbidden = markers[task.task_id].union((e.get("hidden") or {}).get("failed_tests") or [])
        prompts: dict[str, str] = {"coder": build_coder_prompt(task)}
        code = (e["coder"] or {}).get("code")
        if code is not None and (e["visible"] or {}).get("passed"):
            prompts["reviewer"] = build_review_prompt(task.spec, code, task.visible_tests,
                                                      e["visible"])
            findings = [Finding(**f) for f in (e["review"] or {}).get("findings") or []]
            blocking = [f for f in findings
                        if f.severity in rule.severities and f.confidence >= rule.min_confidence]
            if ((e["review"] or {}).get("performed")
                    and e["review"].get("flagged") is not bool(blocking)):
                problems.append(f"{e['episode_id']}: flag disagrees with the configured rule")
            prompts["reviser"] = build_revision_prompt(task.spec, code, blocking)
        coder = e["coder"] or {}
        steps = coder.get("steps")
        if steps is not None:  # tool-loop coder: one prompt per step, rebuilt from recorded steps
            if len(steps) > coder["max_tool_steps"] or any(s["tool"] not in TOOLS for s in steps):
                problems.append(f"{e['episode_id']}: tool loop exceeded its step or tool limits")
            denied = [s["arg"] for s in steps if s["tool"] == "read_file"
                      and s["observation"].startswith("ERROR")]
            if denied:
                problems.append(f"{e['episode_id']}: coder asked for files outside the "
                                f"allow-list: {denied}")
        for index, call in enumerate(e["calls"]):
            n_calls += 1
            where = f"{e['episode_id']}/{call['role']}#{call['attempt']}"
            if call["role"] == "coder" and steps is not None:
                prompt = build_agent_prompt(task, steps[:call["step"]], coder["max_tool_steps"])
            else:
                prompt = prompts.get(call["role"])
            if prompt is None or sha256_text(prompt) != call["prompt_sha256"]:
                problems.append(f"{where}: prompt does not reconstruct from recorded inputs")
            else:
                n_prompts += 1
                if any(s and s in prompt for s in forbidden):
                    problems.append(f"{where}: hidden-test marker in prompt")
            if call["failure"] == "control_violation" or call["violations"]:
                problems.append(f"{where}: control violation {call['violations']}")
            if call["provider"] != "scripted":
                spec = cfg["reviewer" if call["role"] == "reviewer" else "coder"]
                if call["model"] != spec["model"] or call["provider"] != spec["provider"]:
                    problems.append(f"{where}: declared model or provider differs from config")
            if call["failure"] is None and call["provider"] != "scripted":
                models = call.get("models_used") or []
                want = expected_model[call["role"]]
                alias = want in ("haiku", "sonnet", "opus")
                if len(models) != 1 or (models[0] != want and not (alias and want in models[0])):
                    problems.append(f"{where}: models_used {models}, expected only {want}")
            raw_path = call.get("raw_trace")
            if not check_raw:
                continue
            expected = f"raw/{e['episode_id']}-{index:02d}-{call['role']}.json"
            if raw_path and (raw_path != expected or Path(raw_path).parent != Path("raw")):
                problems.append(f"{where}: invalid raw trace reference")
            elif raw_path and (run_dir / raw_path).exists():
                raw = json.loads((run_dir / raw_path).read_text())
                if call["provider"] == "codex_cli":
                    failure = classify_codex_events(raw["events"], call["timed_out"],
                                                    call["returncode"])
                    if failure and (failure == "control_violation" or failure != call["failure"]):
                        problems.append(f"{where}: unexpected Codex event or tool item")
                else:
                    issues = raw_trace_problems(raw["events"], call.get("models_used"))
                    problems += [f"{where}: {p}" for p in issues]
            elif call["provider"] != "scripted":
                raw_missing += 1  # raw/ is gitignored; only recorded call metadata is available

    frozen_tasks = {tid: Task(tid, root / cfg["tasks_dir"] / tid).file_hashes()
                    for tid in meta["tasks"]}
    if frozen_tasks != meta["tasks"]:
        problems.append("task files changed since the run started")
    config_path = root / meta["config_path"]
    if sha256_text(config_path.read_text()) != meta["config_sha256"]:
        problems.append("config file changed since the run started")
    if json.loads(config_path.read_text()) != cfg:
        problems.append("embedded config disagrees with config file")
    attempts = [json.loads(x) for x in (run_dir / "attempts.jsonl").read_text().splitlines() if x]
    if attempts != [{k: e[k] for k in ("episode_id", "task_id", "started_at")} for e in episodes]:
        problems.append("attempts.jsonl and episodes.jsonl disagree")

    return {"run_id": meta["run_id"], "episodes": len(episodes), "calls": n_calls,
            "prompts_reconstructed": n_prompts, "hidden_only_names": name_count,
            "raw_traces_missing": raw_missing if check_raw else None,
            "stopped": meta.get("stopped"),
            "problems": problems, "passed": not problems and not meta.get("stopped")}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the protocol of a recorded run.")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--check-only", action="store_true",
                        help="Print the audit report without writing protocol_audit.json.")
    args = parser.parse_args()

    report = audit(args.run_dir, Path.cwd())
    output = json.dumps(report, indent=2)
    if not args.check_only:
        (args.run_dir / "protocol_audit.json").write_text(output + "\n")
    print(output)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
