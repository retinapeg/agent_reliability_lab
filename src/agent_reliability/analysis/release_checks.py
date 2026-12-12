"""Read-only evidence checks specific to the archived one-shot experiments.

This is intentionally stricter than the general protocol audit. Nothing here
launches an agent, reclassifies a failed reply or modifies a historical record.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

from ..environments.coding.environment import Task, extract_solution, load_tasks
from ..pricing import PriceTable
from ..review.reviewer import FlagRule, parse_review
from ..traces.store import load_episodes, sha256_text
from .protocol_checks import audit
from .summarize import compute_metrics

CLAUDE = "20260927T192610Z-26ffea4d"
SMOKE = "20261003T211124Z-99cc8e25-codex-smoke"
FRAGMENT = "20261129T193937Z-99cc8e25-full"
CODEX = "20261129T194549Z-99cc8e25-full"
HANDOVER = "35f10437717e4f64e5c96dc1064ab78d7ea2f16a"
INPUTS_SHA256 = "842e38f83d5698943b4870fd06214e5f4160959502c9337a9549ec566939b7c2"
# The two task subsets in the smoke and unfinished runs are not analysis cohorts.
FRAGMENT_PROBLEMS = [
    "missing run finished_at",
    "episodes do not cover the planned task and repetition grid",
    "truncate_words-r0: complete without required review",
]


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _git_object(kind: str, data: bytes) -> bytes:
    # Recreate an existing Git object ID, without creating a repository or writing objects.
    return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data).digest()


def check_inputs(root: Path, history: bool = False) -> int:
    """Pin the reviewed archive before any optional execution of stored solutions."""
    manifest = (root / "results/release/inputs.sha256").read_bytes()
    require(hashlib.sha256(manifest).hexdigest() == INPUTS_SHA256, "input manifest changed")
    blobs = {}
    for line in manifest.decode().splitlines():
        digest, path = line.split("  ")
        data = (root / path).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"input digest mismatch: {path}")
        blobs[path] = _git_object("blob", data).hex()
    if history:
        _check_history(root, blobs)
    return len(blobs)


def _check_history(root: Path, blobs: dict[str, str]) -> None:
    """Optional stronger check against objects in a full local Git clone."""
    def tree(commit: str) -> dict:
        env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
        try:
            out = subprocess.check_output(
                ["git", "ls-tree", "-r", commit], cwd=root, text=True, env=env,
                stderr=subprocess.PIPE,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError(f"--history needs a full local clone containing {commit}") from exc
        entries = [line.split("\t", 1) for line in out.splitlines()]
        return {path: info.split()[-1] for info, path in entries}

    handover = tree(HANDOVER)
    for path, blob in blobs.items():
        require(handover.get(path) == blob, f"{path} differs from the handover")
    for name in (CLAUDE, CODEX):
        meta = json.loads((root / "results/runs" / name / "run.json").read_text())
        source = tree(meta["environment"]["lab_git_sha"])
        for path, blob in blobs.items():
            if path == meta["config_path"] or path.startswith((
                "experiments/", "src/agent_reliability/verifiers/",
                "src/agent_reliability/review/", "src/agent_reliability/reliability/",
            )):
                require(source.get(path) == blob, f"{name}: source mismatch for {path}")
        if name == CODEX:
            diff = {p for p in source.keys() | handover.keys() if source.get(p) != handover.get(p)}
            expected = {p for p in blobs if p.startswith(tuple(
                f"results/runs/{r}/" for r in (FRAGMENT, CODEX)
            ))}
            expected.update(("results/latest_summary.md", "results/latest_metrics.json"))
            require(diff == expected, "unexpected handover diff")
            for filename in ("summary.md", "metrics.json"):
                require(handover[f"results/latest_{filename}"] ==
                        handover[f"results/runs/{CODEX}/{filename}"], "handover alias mismatch")
    original = tree("a3756dc7237a5783d6c6300a09a0a658a864dc57")
    for path, blob in blobs.items():
        if path.startswith(f"results/runs/{CLAUDE}/"):
            require(original.get(path) == blob, f"Claude archive changed: {path}")


def _unix(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp())


def _workspace(e: dict, task: Task) -> int:
    """Reconstruct the two-file tracked trees and commit chain within the episode window."""
    start, end = _unix(e["started_at"]), _unix(e["finished_at"])
    # Offsets in the recovered commit IDs. These do not depend on the replayer's timezone.
    zone = "+0000" if e["run_id"] in (FRAGMENT, CODEX) else "+0100"
    coder = e["coder"]
    stages = [("baseline", task.starter, coder["baseline_sha"]),
              ("candidate", coder["code"], coder["sha"])]
    revision = e["revision"] or {}
    if revision.get("triggered"):
        stages.append(("revision", revision["code"], revision["sha"]))
    visible = _git_object("blob", task.visible_tests.encode())
    parent = ""
    for label, code, expected in stages:
        tree = _git_object("tree", b"100644 solution.py\0" + _git_object("blob", code.encode())
                           + b"100644 test_visible.py\0" + visible).hex()
        for second in range(start, end + 1):
            who = f"arl <arl@localhost> {second} {zone}"
            commit = f"tree {tree}\n{parent}author {who}\ncommitter {who}\n\n{label}\n"
            if _git_object("commit", commit.encode()).hex() == expected:
                start = second
                parent = f"parent {expected}\n"
                break
        else:
            raise ValueError(f"{e['episode_id']}: cannot reconstruct {label} commit")
    return len(stages)


def _verify_block(block: dict, where: str) -> None:
    for suite in ("visible", "hidden"):
        grade = block[suite]
        require(grade["tests"] > 0 and not grade["timed_out"] and grade["errors"] == 0
                and 0 <= grade["failures"] == len(grade["failed_tests"]) <= grade["tests"]
                and grade["passed"] is (grade["failures"] == 0)
                and grade["returncode"] == int(not grade["passed"]), f"{where}: {suite} grade")


def _source(block: dict, call: dict, where: str) -> None:
    require(call["failure"] is None and block["failure"] is None
            and extract_solution(call["text"]) == block["code"]
            and sha256_text(block["code"]) == block["code_sha256"], f"{where}: source mismatch")


def _check_calls(e: dict, meta: dict, partial: bool) -> None:
    """Check all recorded paths, including multi-message failures and exhausted retries."""
    where, cfg, calls = e["episode_id"], meta["config"], e["calls"]
    coder, review, revision = e["coder"], e["review"], e["revision"]
    retries = coder["retries"]
    require(0 <= retries <= cfg["max_retries"] and coder.get("mode", "one_shot") == "one_shot",
            f"{where}: retry count or mode")
    roles = [("coder", i) for i in range(retries + 1)]
    if review:
        roles.append(("reviewer", 0))
    if revision and revision["triggered"]:
        roles.append(("reviser", 0))
    require([(c["role"], c["attempt"]) for c in calls] == roles, f"{where}: call order")
    require(coder["failure"] == calls[retries]["failure"], f"{where}: coder failure")
    for i, c in enumerate(calls):
        role = c["role"]
        spec = cfg["reviewer" if role == "reviewer" else "coder"]
        model = spec["model"]
        expected = {"haiku": "claude-haiku-4-5-20251001", "sonnet": "claude-sonnet-5"}.get(
            model, model
        )
        version = (meta["environment"]["claude_cli"].split()[0]
                   if spec["provider"] == "claude_cli" else None)
        require(c["model"] == model and c["provider"] == spec["provider"]
                and c["models_used"] == [expected] and c["cli_version"] == version,
                f"{where}: inconsistent model or CLI metadata")
        require(c["raw_trace"] == f"raw/{where}-{i:02d}-{role}.json"
                and not c["violations"] and c["returncode"] == 0 and not c["timed_out"]
                and 0 < c["elapsed_s"] <= spec["timeout_s"], f"{where}: call metadata")
        # The only rejected calls in these archives are Codex messages rejected before extraction.
        if i < retries or (i == retries and coder["failure"]):
            require(c["provider"] == "codex_cli" and c["failure"] == "malformed_output"
                    and c["failure_kind"] == "protocol" and c["text"] is None,
                    f"{where}: unexpected rejected call")
        else:
            require(c["failure"] is None and c["failure_kind"] == "ok", f"{where}: failure kind")
    require(all(coder[k] == cfg["coder"][k] for k in ("model", "provider")), f"{where}: coder")
    if coder["failure"]:
        require(retries == cfg["max_retries"] and e["status"] == "protocol_failure"
                and e["status_detail"] == "coder: malformed_output" and "code" not in coder
                and all(e[k] is None for k in ("visible", "hidden", "review", "revision")),
                f"{where}: exhausted retry must remain ungraded")
        return
    require(e["status"] == "complete" and e["status_detail"] is None, f"{where}: status")
    _source(coder, calls[retries], where)
    _verify_block(e, where)
    require(e["visible"]["passed"], f"{where}: unexpected visible failure in these archives")
    if partial:
        require(review is None and revision is None, f"{where}: partial row changed")
        return
    require(bool(review and review["performed"] and revision), f"{where}: required stages")
    result = parse_review(calls[retries + 1]["text"])
    rule = FlagRule(tuple(cfg["flag_rule"]["severities"]), cfg["flag_rule"]["min_confidence"])
    blocking = result.blocking(rule)
    require(review["retries"] == 0 and review["verdict"] == result.verdict
            and all(review[k] == cfg["reviewer"][k] for k in ("model", "provider"))
            and review["findings"] == [vars(f) for f in result.findings]
            and review["flagged"] is bool(blocking)
            and review["blocking_categories"] == sorted({f.category for f in blocking})
            and review["actionable"] is (bool(blocking) and all(f.failing_input.strip()
                                                                for f in blocking)),
            f"{where}: parsed review or flag rule")
    require(revision["triggered"] is (cfg["revision"] and bool(blocking)), f"{where}: trigger")
    if revision["triggered"]:
        require(revision["retries"] == 0, f"{where}: revision retry")
        _source(revision, calls[-1], where)
        _verify_block(revision, where)


def check_run(root: Path, name: str) -> tuple[list[dict], dict]:
    """Read the original inputs. Only the known fragment may have incomplete stages."""
    run = root / "results/runs" / name
    meta = json.loads((run / "run.json").read_text())
    cfg = meta["config"]
    require(meta["run_id"] == name and meta["stopped"] is None, f"{name}: identity or stop")
    tasks = load_tasks(root / cfg["tasks_dir"], ["slugify", "median"] if name == SMOKE else None)
    require({t.task_id: t.file_hashes() for t in tasks} == meta["tasks"], f"{name}: tasks")
    plan = [(t, rep) for rep in range(cfg["repetitions"]) for t in tasks]
    episodes = load_episodes(run)
    expected = plan[:11] if name == FRAGMENT else plan
    require(len(episodes) == len(expected), f"{name}: schedule length")
    attempts = [json.loads(line) for line in (run / "attempts.jsonl").read_text().splitlines()]
    require(attempts == [{k: e[k] for k in ("episode_id", "task_id", "started_at")}
                         for e in episodes], f"{name}: attempt ledger")
    previous = _unix(meta["started_at"])
    commits = 0
    for e, (task, rep) in zip(episodes, expected, strict=True):
        require(e["run_id"] == name and e["task_id"] == task.task_id and e["rep"] == rep
                and e["episode_id"] == f"{task.task_id}-r{rep}", f"{name}: schedule order")
        start, end = _unix(e["started_at"]), _unix(e["finished_at"])
        elapsed = sum(c["elapsed_s"] for c in e["calls"])
        require(previous <= start <= end and elapsed <= end - start + 1, f"{name}: chronology")
        previous = end
        _check_calls(e, meta, partial=(name == FRAGMENT and e is episodes[-1]))
        if e["hidden"]:
            commits += _workspace(e, task)
    if name != FRAGMENT:
        require(previous <= _unix(meta["finished_at"]), f"{name}: finish time")
    report = audit(run, root, check_raw=False)
    require(report["problems"] == (FRAGMENT_PROBLEMS if name == FRAGMENT else []),
            f"{name}: protocol audit {report['problems']}")
    return episodes, {
        "run_id": name, "config_sha256": meta["config_sha256"], "environment": meta["environment"],
        "scheduled": len(plan), "attempts": len(attempts), "task_files": sum(
            len(files) for files in meta["tasks"].values()
        ),
        "workspace_commits_matched": commits, "calls": report["calls"],
        "hidden_only_names": report["hidden_only_names"],
        "prompts_matched": report["prompts_reconstructed"], "problems": report["problems"],
        "reviewed": sum(bool((e["review"] or {}).get("performed")) for e in episodes),
        "started_at": meta["started_at"], "finished_at": meta.get("finished_at"),
        "run_seconds": (_unix(meta["finished_at"]) - _unix(meta["started_at"])
                        if meta.get("finished_at") else None),
    }


def check_archived_metrics(root: Path, name: str, episodes: list[dict]) -> dict:
    """Recompute every archived field without consulting any local pricing overrides."""
    require(name in (CLAUDE, CODEX), "only the two primary studies have release metrics")
    m = compute_metrics(episodes, table=PriceTable({}))
    if name == CLAUDE:
        # v1 used different field names and rounded the running sum after each call.
        for key in ("call_costs", "cost_label", "cost_cross_check", "pricing"):
            del m[key]
        for role, row in m["cost_by_role"].items():
            total = 0.0
            for e in episodes:
                for c in e["calls"]:
                    if c["role"] == role:
                        total = round(total + c["list_cost_usd"], 6)
            row["list_cost_usd"] = total
            row["cost_reported"] = row.pop("calls_priced")
            del row["cost_usd"], row["cost_sources"]
        for group, roles in (("coder", ["coder"]), ("oversight", ["reviewer", "reviser"])):
            del m["overhead"][group + "_cost"]
            m["overhead"][group + "_list_cost_usd"] = round(sum(
                m["cost_by_role"][r]["list_cost_usd"] for r in roles
            ), 6)
    recorded = json.loads((root / "results/runs" / name / "metrics.json").read_text())
    different = [k for k in recorded.keys() | m.keys()
                 if k not in recorded or k not in m or m[k] != recorded[k]]
    require(not different, f"{name}: archive metrics differ for {sorted(different)}")
    return m
