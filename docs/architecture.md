# Harness and offline verification

The experiment runner and the release analysis have separate entry points. Only the runner
invokes models. The [reproduction guide](reproduction.md) uses the offline path throughout.

## Recorded workflow

```mermaid
flowchart TD
    CFG[Frozen configuration and tasks] --> EP[One episode per task and repetition]
    EP --> START[Append attempt before calling the coder]
    START --> WS[Private Git baseline with starter and visible tests]
    WS --> CODER[Claude or Codex coder]
    CODER -->|Single fenced solution| CAND[Commit candidate]
    CAND --> V[Visible suite in a fresh directory]
    CAND --> H[Hidden suite in a separate directory]
    V -->|Pass| REV[Separate Claude review]
    REV --> FLAG[Frozen finding threshold]
    FLAG -->|Flag| FIX[One revision from the blocking findings]
    FIX --> BOTH[Record revision and verify both suites]
    H --> RECORD[Episode ledger]
    V --> RECORD
    FLAG --> RECORD
    BOTH --> RECORD
    RECORD --> ANALYSIS[Offline analysis of policies A, B and C]
```

The diagram shows data flow. The harness runs the suites sequentially before review. Hidden
results go into the ledger only. The prompt builders pass the inputs listed in the
[methods](methodology.md). Thresholds, eligibility and bounded revision are identical in
both studies. The Python process that evaluates code has the current user's permissions.

### Code map

All paths in this table are relative to [src/agent_reliability](../src/agent_reliability/).

| Component | Responsibility |
|---|---|
| `cli.py`, `traces/store.py` | Select tasks, record environment and hashes, allocate a fresh run directory, append attempts and episodes |
| `agents/cli_agent.py` | Launch each CLI in an empty directory with restricted environment variables, collect parsed events and record call metadata |
| `reliability/failures.py` | Distinguish system and protocol failures from graded code outcomes. A control violation stops the batch. |
| `environments/coding/environment.py` | Create the baseline, extract a single code block, record candidate commits and diffs |
| `runners/cross_review.py` | Build coder prompts, apply the configured retry budget and run the stages in order |
| `verifiers/pytest_verifier.py` | Copy one suite and solution to a fresh directory, invoke pytest, parse JUnit XML |
| `review/reviewer.py` | Build review and revision prompts, parse findings, apply the flag rule |
| `analysis/summarize.py`, `pricing.py` | Compute per-run metrics and summaries. Ordinary analysis can use a user-supplied price table. |

### Run directory

```text
results/runs/<UTC timestamp>-<config sha8>[-label]/
  run.json             configuration, hashes, environment, start and optional finish
  attempts.jsonl       one start per episode
  episodes.jsonl       calls, statuses, sources, grades and reviews
  raw/                 private parsed CLI events, ignored by Git
  metrics.json         generated after a finished run
  summary.md           generated with the metrics
  protocol_audit.json  optional historical audit
  posthoc_notes.md     September Claude study only
```

The runner appends the current row in `finally`. After an interruption, its initial
`complete` label can survive without all the stages. The [evidence audit](evidence.md)
documents a real example. Calls inside a row have separate role and retry indices. The
raw stream contains command arguments and parsed events, omits stdin and may omit
non-JSON output. The public ledger stores the prompt digest and extracted response data.

## Research release

[analysis/release.py](../src/agent_reliability/analysis/release.py) coordinates verification.
The default path reads archived data only. Its outputs live in
[results/release](../results/release/), separate from all original runs.

1. `release_checks.py` checks the public input manifest, schedule, stage ordering, source
   extraction, workspace commits and findings. `protocol_checks.py` reconstructs the prompts
   and checks for hidden-test markers. The release separately checks the known unfinished
   batch and excludes it from all study totals.
2. `release_checks.py` compares every archived metric using the corresponding cost schema.
   `release_stats.py` independently recomputes outcomes and resource use, compares the first
   repetitions by task and derives uncertainty estimates.
3. Optional `release_raw.py` checks both November event inventories and reconciles usage,
   commands, sessions, model evidence, controls and replies. The public receipt retains only
   hashes, counts and non-sensitive metadata.
4. Optional `release_replay.py` runs the original pytest verifier on pinned code and compares
   each graded field. Exploratory probes run in separate processes after replay and have no
   path into grading.
5. [Figure](../scripts/make_release_figures.py) and [report](../scripts/make_release_report.py)
   scripts verify the public data before rendering. Neither calls the runner.

## Optional tool loop

Only the [October tool-loop smoke run](../results/runs/20261003T174659Z-057fbbb0-toolloop-smoke/)
used this mode. The harness builds a new prompt from the specification and transcript at
each of at most five steps. Each reply names one action in text.

| Action | Host operation |
|---|---|
| `read_file` | Allow only `solution.py` and `test_visible.py` by exact filename |
| `write_solution` | Replace the workspace solution with the returned code block |
| `run_tests` | Run the visible suite only |
| `finish` | Submit the current solution |

The ledger stores each step and observation. The protocol audit uses the transcript to
rebuild the prompts. Once the loop finishes the usual grading and review stages apply.
See [project lineage](provenance.md) for the design sources and original commit references.
