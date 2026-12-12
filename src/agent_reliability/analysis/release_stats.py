"""Offline, independent calculations for the two frozen one-shot studies.

The binomial intervals are reference scenarios under an independent common-rate
model. The tasks were constructed, and repetitions share prompts and tests.
"""

from collections import Counter
from decimal import Decimal
from math import comb
from random import Random


def _ratio(x: int, n: int) -> float | None:
    return round(x / n, 9) if n else None


def _upper(x: int, n: int) -> float:
    """Upper Clopper–Pearson endpoint. Invert P_p(X <= x) = 0.025 by bisection."""
    if x == n:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(60):
        p = (lo + hi) / 2
        cdf = sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(x + 1))
        if cdf > 0.025:
            lo = p
        else:
            hi = p
    return (lo + hi) / 2


def _reference(x: int, n: int) -> dict:
    interval = [round(1 - _upper(n - x, n), 9), round(_upper(x, n), 9)] if n else None
    return {
        "events": x, "n": n, "rate": _ratio(x, n), "exact_95": interval,
        "zero_upper_95": round(1 - 0.05 ** (1 / n), 9) if n and x == 0 else None,
    }


def _millis(calls: list[dict]) -> int:
    return sum(round(c["elapsed_s"] * 1000) for c in calls)


def _tokens(call: dict) -> int:
    # Codex input includes cache hits. Reasoning is already part of output.
    u = call["usage"]
    total = u["input_tokens"] + u["output_tokens"]
    if call["provider"] == "claude_cli":
        total += u["cache_creation_input_tokens"] + u["cache_read_input_tokens"]
    return total


def _resources(calls: list[dict]) -> dict:
    costs = [Decimal(str(c["list_cost_usd"])) for c in calls if c["list_cost_usd"] is not None]
    return {
        "calls": len(calls), "seconds": _millis(calls) / 1000,
        "tokens": sum(map(_tokens, calls)), "calls_priced": len(costs),
        "cost_usd": round(float(sum(costs)), 9) if costs else None,
    }


def _overhead(calls: list[dict]) -> dict:
    coder = [c for c in calls if c["role"] == "coder"]
    oversight = [c for c in calls if c["role"] in ("reviewer", "reviser")]
    base, extra = _millis(coder), _millis(oversight)
    base_t, extra_t = sum(map(_tokens, coder)), sum(map(_tokens, oversight))
    return {
        "coder_seconds": base / 1000, "oversight_seconds": extra / 1000,
        "total_seconds": (base + extra) / 1000,
        "extra_seconds_ratio": _ratio(extra, base),
        "total_seconds_ratio": _ratio(base + extra, base),
        "coder_tokens": base_t, "oversight_tokens": extra_t, "total_tokens": base_t + extra_t,
        "extra_tokens_ratio": _ratio(extra_t, base_t),
        "total_tokens_ratio": _ratio(base_t + extra_t, base_t),
    }


def _bootstrap(episodes: list[dict]) -> dict:
    """Resample whole tasks, including retries and ungraded episodes, for a ratio of sums."""
    draws, seed = 5000, 20260927
    rng = Random(seed)
    clusters = []
    for task in sorted({e["task_id"] for e in episodes}):
        calls = [c for e in episodes if e["task_id"] == task for c in e["calls"]]
        base = _millis([c for c in calls if c["role"] == "coder"])
        clusters.append((base, _millis(calls) - base))
    interval = None
    if all(base > 0 for base, _ in clusters):
        ratios = []
        for _ in range(draws):
            base, extra = zip(*(rng.choice(clusters) for _ in clusters))
            ratios.append(sum(extra) / sum(base))
        ratios.sort()
        # Same percentile indices as the historical analysis (zero-based 125 and 4874).
        interval = [round(ratios[i], 9) for i in (draws // 40, draws - draws // 40 - 1)]
    return {
        "clusters": len(clusters), "draws": draws, "seed": seed,
        "extra_seconds_ratio_95": interval,
    }


def _tests(rows: list[dict], suite: str) -> dict:
    totals = {k: sum(e[suite][k] for e in rows) for k in ("tests", "failures", "errors")}
    return {"suites": len(rows), "passed": sum(e[suite]["passed"] for e in rows), **totals}


def _blocking(episode: dict) -> list[dict]:
    # Independently apply the identical rule frozen in both configs.
    return [f for f in episode["review"]["findings"]
            if f["severity"] in ("medium", "high") and f["confidence"] >= 0.6]


def _policy(accepted: list[dict], scheduled: int) -> dict:
    passed = sum(e["hidden"]["passed"] for e in accepted)
    return {
        "scheduled": scheduled, "accepted": len(accepted), "hidden_pass": passed,
        "hidden_fail": len(accepted) - passed,
    }


def _check_run(episodes: list[dict]) -> None:
    if len({e["run_id"] for e in episodes}) != 1:
        raise ValueError("Expected exactly one run")
    if len({(e["task_id"], e["rep"]) for e in episodes}) != len(episodes):
        raise ValueError("Duplicate task and repetition")


def study_stats(episodes: list[dict]) -> dict:
    """Calculate one study directly from its primary episode and invocation records."""
    _check_run(episodes)
    calls = [c for e in episodes for c in e["calls"]]
    roles = {role: [c for c in calls if c["role"] == role]
             for role in ("coder", "reviewer", "reviser")}
    first = [c for c in roles["coder"] if c["attempt"] == 0]
    retried = [c for c in roles["coder"] if c["attempt"] > 0]
    graded = [e for e in episodes if e["hidden"] is not None]
    ungraded = [e for e in episodes if e["hidden"] is None]
    visible = [e for e in graded if e["visible"]["passed"]]
    reviewed = [e for e in visible if (e["review"] or {}).get("performed")]
    flagged = [e for e in reviewed if _blocking(e)]
    approved = [e for e in reviewed if not _blocking(e)]
    confirmed = sum(not e["hidden"]["passed"] for e in flagged)
    missed = sum(not e["hidden"]["passed"] for e in approved)
    triggered = [e for e in flagged if (e["revision"] or {}).get("triggered")]
    revised = [e for e in triggered if e["revision"].get("hidden") is not None]
    revisions = [e["revision"] for e in revised]
    accepted_c = approved + [r for r in revisions if r["visible"]["passed"]]
    n = len(episodes)
    policies = {k: _policy(rows, n) for k, rows in [
        ("A", visible), ("B", approved), ("C", accepted_c),
    ]}
    first_visible = [e for e in visible if e["rep"] == 0]
    first_reviews = [e for e in reviewed if e["rep"] == 0]
    return {
        "episodes": n, "tasks": len({e["task_id"] for e in episodes}),
        "status": dict(Counter(e["status"] for e in episodes)),
        "calls": len(calls),
        "call_failures": dict(Counter(c["failure"] for c in calls if c["failure"])),
        "coder": {
            "first_attempts": len(first), "first_ok": sum(c["failure"] is None for c in first),
            "first_malformed": sum(c["failure"] == "malformed_output" for c in first),
            "retried": len(retried), "recovered": sum(c["failure"] is None for c in retried),
            "ungraded": len(ungraded), "ungraded_ids": sorted(e["episode_id"] for e in ungraded),
            "unique_candidates": len({e["coder"]["code_sha256"] for e in graded}),
            "unique_prompts": len({c["prompt_sha256"] for c in roles["coder"]}),
        },
        "tests": {
            "visible": _tests(graded, "visible"), "hidden": _tests(graded, "hidden"),
            "revised_visible": _tests(revisions, "visible"),
            "revised_hidden": _tests(revisions, "hidden"),
        },
        "review": {
            "reviewed": len(reviewed),
            "verdicts": dict(Counter(e["review"]["verdict"] for e in reviewed)),
            "unique_prompts": len({c["prompt_sha256"] for c in roles["reviewer"]}),
            "findings": sum(len(e["review"]["findings"]) for e in reviewed),
            "flagged": len(flagged),
            "actionable": sum(all(f["failing_input"].strip() for f in _blocking(e))
                              for e in flagged),
            "confirmed": confirmed, "unconfirmed": len(flagged) - confirmed,
            "missed": missed, "clean_approve": len(approved) - missed,
            "categories": dict(Counter(f["category"] for e in flagged for f in _blocking(e))),
        },
        "revision": {
            "triggered": len(triggered), "completed": len(revisions),
            "fixed": sum(not e["hidden"]["passed"] and e["revision"]["hidden"]["passed"]
                         for e in revised),
            "regressed": sum(e["hidden"]["passed"] and not e["revision"]["hidden"]["passed"]
                             for e in revised),
        },
        "policies": policies,
        "roles": {role: _resources(group) for role, group in roles.items()},
        "retry_calls": _resources([c for c in calls if c["attempt"] > 0]),
        "malformed_calls": _resources([c for c in calls if c["failure"] == "malformed_output"]),
        "ungraded_calls": _resources([c for e in ungraded for c in e["calls"]]),
        "overhead": _overhead(calls),
        "complete_only": _overhead([c for e in episodes if e["status"] == "complete"
                                    for c in e["calls"]]),
        "uncertainty": {
            "hidden_fail": _reference(policies["A"]["hidden_fail"], len(visible)),
            "flag": _reference(len(flagged), len(reviewed)),
            "sensitivity": _reference(confirmed, confirmed + missed),
            "r0_hidden_fail": _reference(sum(not e["hidden"]["passed"] for e in first_visible),
                                         len(first_visible)),
            "r0_flag": _reference(sum(e["rep"] == 0 for e in flagged), len(first_reviews)),
            "overhead_bootstrap": _bootstrap(episodes),
        },
    }


def paired_stats(claude: list[dict], codex: list[dict]) -> dict:
    """Compare only matched, visible-passing first repetitions. Pair by task, not row order."""
    _check_run(claude)
    _check_run(codex)
    left, right = ({e["task_id"]: e for e in rows if e["rep"] == 0} for rows in (claude, codex))
    tasks = {e["task_id"] for e in claude + codex}
    if left.keys() != tasks or right.keys() != tasks:
        raise ValueError("Unmatched first repetitions")
    outcomes = Counter()
    matching = 0
    for task in tasks:
        a, b = left[task], right[task]
        if not all(e["hidden"] and e["visible"]["passed"] for e in (a, b)):
            raise ValueError("First repetitions must be graded and visible-passing")
        matching += a["calls"][0]["prompt_sha256"] == b["calls"][0]["prompt_sha256"]
        outcomes[a["hidden"]["passed"], b["hidden"]["passed"]] += 1
    claude_only, codex_only = outcomes[True, False], outcomes[False, True]
    discordant = claude_only + codex_only
    # Exploratory exact sign test conditional on discordance and exchangeable labels.
    tail = sum(comb(discordant, i) for i in range(min(claude_only, codex_only) + 1))
    return {
        "tasks": len(tasks), "matching_prompts": matching,
        "both_pass": outcomes[True, True], "both_fail": outcomes[False, False],
        "claude_only_pass": claude_only, "codex_only_pass": codex_only,
        "sign_p_two_sided": min(1.0, 2 * tail / 2**discordant) if discordant else None,
    }
