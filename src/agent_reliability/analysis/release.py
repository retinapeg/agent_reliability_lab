"""Rebuild or verify the research release offline, without running an agent.

From repository root: PYTHONPATH=src python -m agent_reliability.analysis.release
Use --replay for frozen code execution, --history for full Git objects, and
--raw only with both private November trace directories. Read-only by default.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

from .release_checks import (
    CLAUDE,
    CODEX,
    FRAGMENT,
    HANDOVER,
    SMOKE,
    check_archived_metrics,
    check_inputs,
    check_run,
    require,
)
from .release_raw import audit_raw
from .release_replay import replay
from .release_stats import paired_stats, study_stats
from .summarize import classify_episode

# The default public check validates the receipts' integrity, not their private inputs.
RECEIPTS = {
    "raw_audit.json": "0c57da2ba62441ffe7372257f49bc5954e78d529d84cc91b0d79a6c456a89cc7",
    "replay.json": "63882a6b50806f8a81937e2d3d1b4364416a1f17e0819dc9d71114d321492265",
}


def _encode(data: dict) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
            + "\n").encode()


def _episodes_csv(episodes: list[dict]) -> bytes:
    dest = io.StringIO()
    out = None
    for e in episodes:
        r = classify_episode(e)
        calls = e["calls"]
        row = {k: e[k] for k in ("run_id", "episode_id", "task_id", "rep", "status")}
        row.update(
            calls=len(calls), retries=sum(c["attempt"] > 0 for c in calls),
            malformed=sum(c["failure"] == "malformed_output" for c in calls),
            candidate_sha256=e["coder"].get("code_sha256"),
            visible_pass=r["visible_pass"] if r["code"] else None,
            hidden_pass=r["hidden_pass"], verdict=(e["review"] or {}).get("verdict"),
            flagged=r["flagged"], revision_sha256=(e["revision"] or {}).get("code_sha256"),
            revised_hidden_pass=r["revised_hidden_pass"],
            a_accept=r["a_accept"], b_accept=r["b_accept"], c_accept=r["c_accept"],
            c_hidden_pass=r["c_hidden_pass"],
        )
        for role in ("coder", "reviewer", "reviser"):
            millis = sum(round(c["elapsed_s"] * 1000) for c in calls if c["role"] == role)
            row[role + "_seconds"] = f"{millis / 1000:.3f}"
        if out is None:
            out = csv.DictWriter(dest, fieldnames=list(row), lineterminator="\n")
            out.writeheader()
        out.writerow(row)
    return dest.getvalue().encode()


def _compare(s: dict, m: dict) -> None:
    """Cross-check the separate implementation against the archive-compatible one."""
    for key in ("episodes", "tasks", "status", "calls", "call_failures"):
        require(s[key] == m[key], f"independent calculation differs: {key}")
    for policy, observed in s["policies"].items():
        old = m["config_" + policy]
        require(observed["accepted"] == old["accepted"]
                and observed["hidden_fail"] == old["accepted_hidden_fail"], f"policy {policy}")
    for role, legacy in m["cost_by_role"].items():
        require(all(s["roles"][role][k] == legacy[k] for k in ("calls", "seconds", "tokens")),
                f"resources differ for {role}")
    for outcome, n in m["review_outcomes"].items():
        require(s["review"][outcome] == n, f"review classification: {outcome}")
    require(s["review"]["flagged"] == m["flagged"] and s["retry_calls"]["calls"] == m["retries"]
            and s["revision"]["fixed"] == m["config_C"]["fixed"], "flags, fixes or retries")


def _matches(smoke: list[dict], codex: list[dict]) -> list[dict]:
    """Show all same-task, same-repetition smoke comparisons, including nonmatches."""
    full = {e["episode_id"]: e for e in codex}
    pairs = []
    for a in smoke:
        b = full[a["episode_id"]]
        ca, cb = (next(c for c in e["calls"] if c["role"] == "reviewer") for e in (a, b))
        pairs.append({
            "episode_id": a["episode_id"],
            "same_source": a["coder"]["code"] == b["coder"]["code"],
            "same_review_prompt": ca["prompt_sha256"] == cb["prompt_sha256"],
            "same_reported_reviewer": ca["models_used"] == cb["models_used"],
            "smoke_flag": a["review"]["flagged"], "november_flag": b["review"]["flagged"],
        })
    return pairs


def build(root: Path, *, history=False, raw=False, regrade=False) -> dict[str, bytes]:
    """Return reproducible output bytes. Never overwrite or refresh a source archive."""
    inputs = check_inputs(root, history)
    runs, evidence = {}, {}
    metrics = {}
    for label, name in (("claude", CLAUDE), ("codex", CODEX), ("october_smoke", SMOKE),
                        ("unfinished", FRAGMENT)):
        rows, report = check_run(root, name)
        runs[name] = rows
        evidence[label] = report
        if name not in (CLAUDE, CODEX):
            continue
        m = check_archived_metrics(root, name, rows)
        independent = study_stats(rows)
        _compare(independent, m)
        metrics[label] = dict(independent, run_id=name, archived_overhead=m["overhead"],
                              archived_bootstrap=m["bootstrap_95ci"])
    metrics["paired_r0"] = paired_stats(runs[CLAUDE], runs[CODEX])
    audit = {
        "handover": HANDOVER, "pinned_inputs": inputs, "runs": evidence,
        "post_hoc_smoke_pairs": _matches(runs[SMOKE], runs[CODEX]),
    }
    outputs = {
        "metrics.json": _encode(metrics), "audit.json": _encode(audit),
        "episodes.csv": _episodes_csv(runs[CLAUDE] + runs[CODEX]),
    }
    if raw:
        outputs["raw_audit.json"] = _encode({
            name: audit_raw(root / "results/runs" / name, runs[name]) for name in (FRAGMENT, CODEX)
        })
    if regrade:
        outputs["replay.json"] = _encode(replay(root))
    for name, digest in RECEIPTS.items():
        data = outputs[name] if name in outputs else (root / "results/release" / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"{name}: evidence receipt differs")
    return outputs


def verify(root: Path, *, write=False, **options) -> dict:
    outputs = build(root, **options)
    for name, content in outputs.items():
        path = root / "results/release" / name
        if write:
            require(path.resolve() == root.resolve() / "results/release" / name
                    and not path.is_symlink() and (not path.exists() or path.stat().st_nlink == 1),
                    f"{name}: linked output refused")
            path.write_bytes(content)
        require(path.read_bytes() == content, f"{name}: derived release artifact differs")
    return json.loads(outputs["metrics.json"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh derived release files only")
    parser.add_argument("--history", action="store_true", help="also verify source Git objects")
    parser.add_argument("--replay", action="store_true",
                        help="execute pinned solutions as the current user (requires pytest)")
    parser.add_argument("--raw", action="store_true",
                        help="require and reconcile both private November trace directories")
    args = parser.parse_args()
    try:
        metrics = verify(Path.cwd(), write=args.write, history=args.history,
                         regrade=args.replay, raw=args.raw)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print(f"Release verification failed: {exc}", file=sys.stderr)
        return 1
    for label in ("claude", "codex"):
        m = metrics[label]
        print(f"{label}: {m['status']['complete']}/{m['episodes']} complete, "
              f"{m['policies']['A']['hidden_fail']} hidden failures, "
              f"{m['review']['flagged']} flags, {m['calls']} calls. Archived metrics match.")
    print("Unfinished run excluded. No model calls.")
    print("Git history checked." if args.history else "Git history not requested.")
    print("Frozen replay and separate probes matched." if args.replay else "Replay receipt only.")
    print("November raw streams matched. Claude v1 raw unavailable."
          if args.raw else "Private streams not read. Raw audit receipt only.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
