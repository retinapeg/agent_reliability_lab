# Evidence audit

The archive supports a comparison of **two recorded workflows**. The public files let a reader
recompute outcomes and replay stored code. The November streams add evidence about CLI behaviour.
The exact state of the November working tree and the identity of the model that served Codex
requests remain unresolved.
See the [machine-readable audit](../results/release/audit.json) for run environments,
schedule checks and prompt counts, and the [methods](methodology.md) for scoring rules.

## Which runs contribute

Each link opens the original run metadata. Starts match `attempts.jsonl` to `episodes.jsonl`
by episode, task and start time. Calls count all CLI invocations in the archived rows,
including retries. Raw coverage counts the streams recovered for this audit.

| Run | Starts | Recorded calls | Raw coverage | Use |
|---|---:|---:|---:|---|
| [20260927T192123Z-26ffea4d-smoke](../results/runs/20260927T192123Z-26ffea4d-smoke/run.json) | 2 | 4 | 0/4 | Pipeline check |
| [20260927T192610Z-26ffea4d](../results/runs/20260927T192610Z-26ffea4d/run.json) | 12 | 27 | 0/27 | **Claude study** |
| [20261003T174659Z-057fbbb0-toolloop-smoke](../results/runs/20261003T174659Z-057fbbb0-toolloop-smoke/run.json) | 1 | 7 | 0/7 | Different coder mode |
| [20261003T211124Z-99cc8e25-codex-smoke](../results/runs/20261003T211124Z-99cc8e25-codex-smoke/run.json) | 6 | 15 | 0/15 | Two tasks, post-hoc comparisons only |
| [20261129T193937Z-99cc8e25-full](../results/runs/20261129T193937Z-99cc8e25-full/run.json) | 11 | 23 | 23/23 | Unfinished, excluded |
| [20261129T194549Z-99cc8e25-full](../results/runs/20261129T194549Z-99cc8e25-full/run.json) | 36 | 77 | 77/77 | **Codex study** |

Both primary runs have a finish time, a null stop reason and the full task-by-repetition
schedule. The Codex schedule includes one exhausted retry. Its episode stays in the 36 starts
and has no candidate, test result or review. The [public ledger](../results/release/episodes.csv)
keeps the two cohorts separate.

### Why the earlier November batch is excluded

It lacks `finished_at`, covers 11 of 36 starts and contains only ten reviews. Its last row,
`truncate_words-r0`, says `complete` despite passing visible tests and lacking a review.
[Episode.run](../src/agent_reliability/runners/cross_review.py) sets that status before work
and appends in `finally`. An interruption can leave such a row. About 36.6 of the last episode's
78 seconds are unexplained by recorded calls and grading. The record cannot establish why
the batch ended or whether an additional invocation began. The 23 calls are a lower bound.
No outputs from this batch fill gaps in the later run.

## What Git establishes

The handover branch `handover/2026-12-12-neo` points to
`35f10437717e4f64e5c96dc1064ab78d7ea2f16a`. Its ten changes relative to `7b576ea` are
the eight November run files and two `results/latest_*` aliases. The aliases match the later
November run in that snapshot. The original Claude archive matches `a3756dc`.
The [input manifest](../results/release/inputs.sha256) pins 105 files from the handover.
Hashes identify the recovered bytes. They cannot establish an independent chain of custody.

| Study | Runner commit | Recorded dirty flag | Original configuration and SHA-256 |
|---|---|---|---|
| Claude | `b602543` | false | [v1](../configs/cross_review_v1.json) · `26ffea4db274ff809b4373b8a550b9437979b38836961fb7de4dd8168683f600` |
| Codex | `7b576ea` | true | [v2](../configs/cross_review_v2_codex.json) · `99cc8e25392a0e8c1276c8f60511dc68eb76a936e449b09c20c5a1474b0a207c` |

Both configuration files match the embedded JSON and recorded digests. All 60 task files
match both run manifests and both source commits. The verifier, reviewer and failure classifier
also agree across these commits. Other code changed, including the runner and token accounting.

The unfinished run records `7b576ea` and a clean tree. Its last row ended at 19:45:46 UTC,
three seconds before the target began. [The CLI](../src/agent_reliability/cli.py) samples
Git status before writing the new run metadata. The earlier batch's untracked outputs could
explain the dirty flag. No contemporaneous diff or whole-tree snapshot survives here.
The handover contains no harness changes. Temporary edits at execution time remain possible.

## Isolation evidence

The [public checks](../src/agent_reliability/analysis/release_checks.py) reconstructed all
27 Claude and 77 Codex harness prompts from the recorded inputs, including retries. Every
SHA-256 matched. A separate cross-task check of these prompts, the 15 October Codex smoke
prompts and the 23 earlier November prompts found no hidden filename, complete hidden suite
or occurrence of any of the 47 test function names exclusive to the hidden suites.

The code path gives the coder the specification, starter and visible tests. The reviewer gets
the specification, candidate, visible tests and visible result counts. A revision receives the
specification, candidate and blocking findings. The [verifier](../src/agent_reliability/verifiers/pytest_verifier.py)
runs the suites separately in fresh directories.

Rebuilding Git trees from only `solution.py` and `test_visible.py`, then hashing commits with
the archived parent chain and timestamps within each episode, recovered **27 Claude and 70
Codex workspace commit IDs**. These corroborate tracked content. Untracked files, semantic
leakage, prior exposure and provider-added context remain outside the check. The verifier
executes Python with the current user's permissions. A temporary directory provides no
security boundary for untrusted code.

## Model and trace evidence

**Claude study.** The CLI 2.1.283 call records associate `haiku` with
`claude-haiku-4-5-20251001` for 12 coding and three revision calls, and `sonnet` with
`claude-sonnet-5` for 12 reviews. The [historical audit](../results/runs/20260927T192610Z-26ffea4d/protocol_audit.json)
reports zero missing traces at that time. None of the 27 streams was recovered in this checkout
or its reachable Git history. The model and control evidence here relies on the archived records.

**Codex study.** All 42 coder command lines requested `gpt-6-sol` at medium reasoning effort.
The effort comes from the [adapter](../src/agent_reliability/agents/cli_agent.py) default.
The adapter copies the request into `models_used`. The Codex CLI 0.172.0 event streams give
no served-model identifier. Seven completed turns emitted two agent messages and violated
the single-message contract despite recorded exit code zero. Six first attempts were rejected.
Five retries recovered and `chunked-r2` exhausted its retry. The rejected messages remain ungraded.

All 35 November target reviews report `claude-sonnet-5` in Claude CLI 2.1.323 initialization,
assistant messages and model usage. Each review had one turn, empty tool and MCP lists,
zero reported web requests and zero spawned subagents. Initialization still enumerated six
plugins, 19 skills and five agents. The streams show no invocation of those extensions.
The 77 streams have distinct session or thread identifiers. Neither provider's stored stream
includes the prompt sent on standard input. The Codex adapter discards non-JSON stdout.

### Three timing measures

The target spans 1,391 seconds. Summed harness times include 547.443 seconds for coding
and 825.041 seconds for review, including process startup and shutdown. The review streams
separately sum to 791.189 seconds of CLI-reported duration and 784.556 seconds of API duration.
The [metrics](../results/release/metrics.json) use the harness times for both roles.
These records cannot independently certify the harness clock or a bill.

## Rechecking the evidence

From the repository root, run `PYTHONPATH=src python -X utf8 -m agent_reliability.analysis.release`.
The default check recomputes the public analysis and verifies the published receipt hashes.
Add `--history` for the Git checks in a full local clone or `--replay` to execute the pinned
solutions with pytest and compare the [replay receipt](../results/release/replay.json).
Replay keeps exploratory examples separate from the frozen outcomes.

Only holders of both November trace directories can run `--raw`. The [private check](../src/agent_reliability/analysis/release_raw.py)
requires the exact file inventory, reconciles call arguments, outcomes, usage and control
evidence, and regenerates the [public receipt](../results/release/raw_audit.json).
Its target manifest SHA-256 is `9f51de85d9d85bd9f8cb4719ae128597cd48969c8d788f4d2bd88e708153c082`.
Each manifest line contains a file digest, two spaces, the run-relative filename and an LF,
sorted by filename. A receipt alone cannot verify the underlying events. The private streams
contain identifiers and machine-local data and stay [outside Git](../.gitignore).
