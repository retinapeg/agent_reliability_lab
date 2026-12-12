"""Offline replay of inspected source only. No inference and no writes to the frozen suites.

The original verifier executes Python as the local user. Never use this as a
sandbox for arbitrary submissions. Check the pinned inputs before executing code.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from ..environments.coding.environment import HIDDEN, VISIBLE
from ..traces.store import load_episodes
from ..verifiers.pytest_verifier import run_tests
from .release_checks import CLAUDE, CODEX, SMOKE, check_inputs, require

GRADE_FIELDS = ("tests", "failures", "errors", "failed_tests", "returncode", "timed_out", "passed")
# Diagnostic inputs from archived reviews. These NEVER enter a task or a policy.
PROBES = {
    "median": "median([1e308, 1e308])",
    "roman_to_int": r"roman_to_int('III\n')",
    "camel_to_snake": "camel_to_snake('aÉve')",
}


def _probe(source: str, task: str) -> str:
    # Keep the diagnostic separate from pytest, the frozen suites and the scoring path.
    script = source + f"""
try:
    print(repr({PROBES[task]}))
except (ValueError, KeyError) as exc:
    print(type(exc).__name__)
"""
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-"], input=script, text=True, cwd=cwd,
            env={"HOME": cwd}, timeout=10, capture_output=True, check=True,
        )
    return proc.stdout.strip()


def _examples(tasks: Path, rows: dict) -> dict:
    examples = {}
    for task, expression in PROBES.items():
        outputs = {"reference": _probe((tasks / task / "reference.py").read_text(), task)}
        for label, episodes in rows.items():
            for e in episodes:
                if e["task_id"] != task:
                    continue
                for stage in ("coder", "revision"):
                    block = e[stage] or {}
                    if "code" in block:
                        outputs[f"{label}/r{e['rep']}/{stage}"] = _probe(block["code"], task)
        examples[task] = {"expression": expression, "observed_repr_or_exception": outputs}
    return examples


def replay(root: Path) -> dict:
    """Re-run both suites once per distinct task, code and suite, compare every saved grade."""
    check_inputs(root)
    tasks = root / "experiments/coding_cross_review/tasks"
    rows = {k: load_episodes(root / "results/runs" / run) for k, run in (
        ("claude", CLAUDE), ("codex", CODEX), ("october_smoke", SMOKE)
    )}
    verify = lru_cache(maxsize=None)(run_tests)
    studies = {}
    for label in ("claude", "codex"):
        failures = {}
        comparisons = tests = 0
        for e in rows[label]:
            for stage in ("coder", "revision"):
                source = e[stage] or {}
                if "code" not in source:
                    continue
                grade = e if stage == "coder" else source
                for suite, filename in (("visible", VISIBLE), ("hidden", HIDDEN)):
                    actual = verify(source["code"], tasks / e["task_id"] / filename)
                    where = f"{e['episode_id']}/{stage}/{suite}"
                    for key in GRADE_FIELDS:
                        require(actual[key] == grade[suite][key], f"{where}: {key} differs")
                    comparisons += 1
                    tests += actual["tests"]
                    if actual["failed_tests"]:
                        failures[where] = actual["failed_tests"]
        studies[label] = {"suite_records_matched": comparisons, "test_cases_in_records": tests,
                          "reproduced_failures": failures}
    return {
        "compared_fields": list(GRADE_FIELDS),
        "distinct_suite_executions": verify.cache_info().misses,
        "identical_suite_results_reused": verify.cache_info().hits,
        "studies": studies, "post_hoc_only": _examples(tasks, rows),
    }
