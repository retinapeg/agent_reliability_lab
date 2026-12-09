# Status

Last checked 2026-12-09, at commit `7b576ea`. For the dated work log, see [STATE.md](STATE.md).

## What it is

This is a small Python harness that tests whether an independent model review catches coding defects that already pass deterministic tests, and what that review costs. Each episode runs coder → visible tests → hidden tests → independent review → one revision on 12 small tasks. The harness records every call and audits the run afterwards.

## Does it work?

**Yes, offline.** On a fresh clone with Python 3.13, an empty `HOME` and no pricing file:

- install succeeds
- **69/69 tests pass**
- the read-only protocol audit of the first run passes (12 episodes, 27/27 prompts rebuilt)
- re-analysing a copy of the first run reproduces the README numbers

Live runs (`run`) were not re-checked. They call models through logged-in Claude Code / Codex CLIs, and that costs money.

## Commands (run from the repo root)

These were all run for this file:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pytest -q          # 69 passed, no model calls

# Read-only audit of the first run (exit code 1 means it found a problem)
python -m agent_reliability.analysis.protocol_checks --check-only results/runs/20260927T192610Z-26ffea4d

# Recompute metrics on a copy, never on a committed run
D=$(mktemp -d) && cp -r results/runs/20260927T192610Z-26ffea4d "$D/run"
python -m agent_reliability analyze "$D/run" --no-latest
```

This one starts a live experiment. It calls models and costs money, and it was **not** run for this file:

```bash
python -m agent_reliability run --config configs/cross_review_v1.json --no-latest
```

Watch out for three things:

- **Run from the repo root.** Paths resolve against the current directory.
- **`run` and `analyze` both overwrite `results/latest_*` unless you pass `--no-latest`.** Those files back the README numbers.
- **`analyze` with no run directory picks the newest run**, which is currently the Codex smoke run. It does that because `results/LATEST` doesn't exist.

## Unfinished

- **Codex coder** (`configs/cross_review_v2_codex.json`): only a 6-episode smoke run so far. The full batch hasn't been run.
- **Tool-loop coder** (`configs/cross_review_tool_loop_v1.json`): only a 1-episode smoke run, and only with the Claude CLI.
- **Smoke runs:** both were made from a dirty tree. The Codex run has no committed `protocol_audit.json`. A read-only check passes (15/15 prompts rebuilt), but its raw traces aren't in this checkout, so the full audit can't be rebuilt here.
- **Cost code:** it changed after the earlier runs. Their tracked `metrics.json` and `summary.md` still use the old cost keys. The new cost code has not been used in a live run.
- **Hygiene:** there is no CI, and ruff isn't pinned. ruff 0.17.6 reports 39 findings, while STATE.md recorded 38. That difference wasn't investigated.

## Next three steps

1. From a clean tree, run the full Codex batch (not run yet):
   `python -m agent_reliability run --config configs/cross_review_v2_codex.json --no-latest`
2. Run the protocol audit on that run while its raw traces are still present, and commit the run with its `protocol_audit.json`.
3. Compare the Codex coder with the v1 Haiku coder, then update the README's Status paragraph and add the result.

## Open decisions

1. The README says "Under active development", but the last commit was 2026-11-23. Keep that wording, or change it to something like "paused"?
2. Should the older runs' tracked `metrics.json` and `summary.md` be regenerated with the new cost lines, or left frozen as recorded? The README currently explains the schema difference.
3. Keep both STATE.md (the dated log) and STATUS.md, or fold one into the other?
4. Add a CI workflow that runs `pytest`? Pull requests currently have no checks.

## Clean-up candidates (not done)

- `.DS_Store` is tracked in git. It could be untracked and added to `.gitignore`.
- Pin ruff, then fix or accept the 39 findings. 12 of them can be fixed automatically.
- Add a `results/LATEST` pointer, or make `analyze` require a run directory.
- One overlong line in the README's smoke-run paragraph should be rewrapped.
