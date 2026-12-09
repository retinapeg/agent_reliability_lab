# Status

Last checked 2026-12-09. This is the single status file: it replaces `STATE.md`, whose log is kept at the bottom under "Log".

## What it is

A Python harness that asks whether an independent model review catches coding defects that already pass deterministic tests, and what that review costs.
Each episode runs coder → visible tests → hidden tests → review → one revision on 12 small tasks, and every model call is recorded and audited afterwards.

## Does it work?

**Yes, offline.** On a fresh clone with Python 3.13, an empty `HOME` and no pricing file:

- install succeeds
- **69/69 tests pass**
- the read-only protocol audit of the first run passes (12 episodes, 27/27 prompts rebuilt)
- re-analysing a copy of the first run reproduces the README numbers

GitHub Actions runs the same tests on every push and pull request, on Python 3.11 and 3.13.

Live runs (`run`) were not re-checked. They call models through logged-in Claude Code / Codex CLIs, and that costs money.

## Commands (run from the repo root)

These need **Python 3.11 or newer**, and they were all run for this file:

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

# Lint with the pinned ruff (39 known findings, so this exits 1)
python -m pip install -e '.[dev]'
ruff check .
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
- **Cost code:** it has not yet been used in a live run.
- **Older runs:** their tracked `metrics.json` and `summary.md` files use cost keys that predate the current cost code. They stay frozen as recorded.
- **Lint:** ruff is pinned at 0.17.6 and reports 39 findings, which are not fixed. The log below recorded 38 under an unpinned ruff, and that difference wasn't investigated. CI does not run ruff.

## Next three steps

1. From a clean tree, run the full Codex batch (not run yet):
   `python -m agent_reliability run --config configs/cross_review_v2_codex.json --no-latest`
2. Run the protocol audit on that run while its raw traces are still present, and commit the run with its `protocol_audit.json`.
3. Compare the Codex coder with the v1 Haiku coder, then update the README's Status paragraph and add the result.

## Open decisions

None at the moment.

## Clean-up candidates (not done)

- Fix or accept the 39 ruff findings. 12 of them can be fixed automatically.
- Add a `results/LATEST` pointer, or make `analyze` require a run directory.
- One overlong line in the README's smoke-run paragraph should be rewrapped.

## Codex smoke setup

These are the setup notes carried over from `STATE.md`:

- The tool-loop commits are pushed.
- The reviewer is pinned to claude-sonnet-5, so only the coder changes from v1.
- gpt-6-sol runs at hard-coded medium effort, so the results compare coders, not providers.
- The Codex model is declared, not read from usage.
- The tool loop has only been run live with claude_cli.

## Log

This is the dated log moved from `STATE.md`, unchanged. Its "next" lines are historical; the current plan is above.

### 2026-10-03 20:41 UTC — agent_arena run: codex-smoke
- ran: claude (claude-sonnet-5) on codex-smoke.md; run 20261003T204130Z-codex-smoke-49dac0
- result: 3 PASS, 0 FAIL, 6 UNKNOWN; verified=False; est. cost null
- next: resolve UNKNOWN check 'log has no BATCH STOPPED': /tmp/codex-smoke.log not found

### 2026-10-03 21:14 UTC — agent_arena run: codex-smoke
- ran: claude (claude-sonnet-5) on codex-smoke.md; run 20261003T211118Z-codex-smoke-824939
- result: 9 PASS, 0 FAIL, 0 UNKNOWN; verified=True; est. cost null
- next: run the full v2 Codex batch and compare coders against v1

### 2026-10-03 — costs derived from tokens; no more $0.0000 for unreported cost
- fixed: `compute_metrics()` started every role's cost at 0.0, so Codex roles (no CLI cost)
  were summarised as $0.0000. Costs are now derived per call at analysis time:
  `cli_reported` if the CLI gave one, else `api_estimate` from tokens and the price table, else
  `unpriced` (null). Roles print "$X (k/n calls priced)" or "not reported".
- added: `src/agent_reliability/pricing.py` (identical to the orchestrator's), reading
  `$AGENT_PRICING_FILE` or `~/.agent-arena/pricing.toml`; a Claude cross-check line (CLI-reported
  vs API estimate for the same calls); the 5m/1h cache-write split is now kept in Claude usage;
  `tests/test_costs.py` (6 tests); 69 pass. Ruff: 38 findings, the same as before this change.
- re-ran the summary for 20261003T211124Z-99cc8e25-codex-smoke: coder $0.0933 (6/6 calls
  priced); review + revision $0.1643 (9/9). Cross-check: CLI $0.1100 vs estimate $0.0958
  (−12.9%), because this run's episodes predate the 5m/1h split; priced from the raw traces
  with the 1h rate the estimate is $0.1100 (gap 0.0%).
- changed metrics keys: `overhead.coder_list_cost_usd` / `oversight_list_cost_usd` are replaced
  by `overhead.coder_cost` / `oversight_cost` ({cost_usd, calls_priced, calls}). The tracked
  metrics.json and summary.md of older runs were not regenerated.
- not verified: a live run with the new code (no model calls were made).
- next: regenerate the tracked summaries if the README numbers should use the new cost lines.

### 2026-10-03 — review fixes: long-context rule, .claude/ ignored
- `src/agent_reliability/pricing.py` re-synced with the orchestrator: the >272K long-context
  rates apply only to a record marked as a single request. Lab call records are totals of one
  CLI invocation, so they are priced at base rates and marked "long context unknown" when over
  the limit. No figure for the codex-smoke run changed (largest record is far below 272K).
- `.claude/` added to .gitignore. 69 tests pass; ruff findings unchanged at 38 (pre-existing).
