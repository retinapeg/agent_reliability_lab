# Methods and statistical interpretation

Does a separate review catch defects in code that passes its visible tests? How much
additional time and token usage does oversight require? A [documented Unicode
defect](provenance.md) in an earlier project motivated these questions. That case
contributes no observations here.

## Study populations

Both one-shot studies use the same [12 Python tasks](../experiments/coding_cross_review/tasks/).
The experimenter specified edge cases such as Unicode handling, validation and non-mutation
while giving each task just three visible tests. This deliberately leaves gaps for a
reviewer to find. The same author wrote the hidden suites. They measure selected
specification violations and can miss others. [Repository tests](../tests/test_tasks_and_verifier.py)
check each reference against both suites, each starter against the visible suite and
a known Unicode defect that passes only the visible suite. There are no independent
human correctness labels.

| Study | Frozen configuration | Included run | Scheduled episodes |
|---|---|---|---:|
| September, Claude coder | [v1](../configs/cross_review_v1.json) | [20260927T192610Z-26ffea4d](../results/runs/20260927T192610Z-26ffea4d/) | 12 × 1 |
| November, Codex coder | [v2](../configs/cross_review_v2_codex.json) | [20261129T194549Z-99cc8e25-full](../results/runs/20261129T194549Z-99cc8e25-full/) | 12 × 3 |

An **episode** is one scheduled task and repetition within a run. An **attempt** in
`attempts.jsonl` records an episode start. Inside an episode, each CLI invocation has a
role and a zero-based attempt index. Thus `r0` selects the first repetition of each task,
including any retries in those episodes. Selecting coder attempt zero across all
repetitions answers a different question about first-try success.

The September pipeline smoke test and both October smoke runs are excluded from study
totals. The [earlier November batch](../results/runs/20261129T193937Z-99cc8e25-full/)
has only 11 of 36 starts, no run finish time and one visible pass without its required
review. The [runner](../src/agent_reliability/runners/cross_review.py) sets the default
status to `complete` and appends in `finally`. The release checks the schedule and required
stages independently of that label. No rows from the earlier batch fill missing outcomes.

## Frozen episode and decisions

1. A private Git workspace starts with the starter as `solution.py` and the visible
   tests. The coder receives the specification, starter and visible tests. The harness
   extracts one fenced Python block and commits the candidate. Codex also requires
   exactly one completed agent message. Neither study uses the later tool-loop mode.
2. The [verifier](../src/agent_reliability/verifiers/pytest_verifier.py) copies the source
   and one suite at a time to fresh directories. A pass requires exit code zero, at
   least one test, no timeout (60 seconds per suite), and no failures or errors in
   pytest's JUnit results. A visible failure ends the episode.
3. The reviewer gets the specification, candidate, visible tests and visible result
   counts in a separate call. The [parser](../src/agent_reliability/review/reviewer.py)
   accepts a JSON review with an optional outer Markdown fence. A **flag** requires a
   finding of medium or high severity with confidence ≥ 0.6. The verdict string alone
   cannot trigger revision. An actionable flag has nonempty failing inputs for every
   blocking finding.
4. A flag triggers one revision using the specification, original candidate and
   blocking findings. Both suites run again. There is no second review. A hidden
   failure becoming a pass counts as a fix. The reverse counts as a regression.

The [CLI wrappers](../src/agent_reliability/agents/cli_agent.py) request tool-free
calls with a 300-second timeout. For Claude the harness sets the advisor-disable
variable and screens usage for undeclared models, tool blocks and unexpected iterations.
Both studies record the reviewer as `claude-sonnet-5`. Codex records `gpt-6-sol`
from the request. Its event stream supplies no independent served-model identity.

All three policies reuse the original candidate within each episode. Hidden results
supply evaluation outcomes only.

| Policy | Acceptance rule | Code evaluated for accepted hidden failures |
|---|---|---|
| A | Visible tests pass | Original |
| B | A passes and a completed review raises no flag | Original |
| C | B passes, or a flagged candidate's revision passes visible tests | Original for B passes, revised otherwise |

## Denominators and missing outcomes

| Quantity | Numerator | Denominator |
|---|---|---|
| Completion | Episodes completing required stages | Scheduled episodes |
| Initial hidden failure rate | Initial hidden failures among visible passes | Initial visible passes |
| Flag rate | Flagged candidates | Reviewed visible passes |
| Reviewer sensitivity to hidden failures | Flagged hidden failures | Reviewed hidden failures |
| Policy coverage | Accepted episodes | Scheduled episodes |
| Failure among accepted submissions | Accepted code failing hidden tests | Submissions accepted by that policy |

A flag on a hidden failure is **confirmed** at candidate level. A flag on a hidden
pass is **unconfirmed**, since the suite may miss a valid finding. An unflagged hidden
failure is **missed**. The archived `clean_approve` category means an unflagged hidden
pass, even if a low-confidence finding was present. Agreement does not establish that
a reviewer identified the cause of the test failure. The [September reading of individual
findings](../results/runs/20260927T192610Z-26ffea4d/posthoc_notes.md) and the
[additional probes](../results/release/replay.json) are post hoc and leave all grades intact.

The [failure rules](../src/agent_reliability/reliability/failures.py) distinguish
malformed replies (protocol) from timeouts, CLI errors, provider errors, rate limits
and control violations (system). A control violation stops the batch. Other listed
failures allow one retry per stage. Every invocation counts toward resource usage.
The exhausted Codex retry on `chunked-r2` contributes to the 36 scheduled episodes.
Its grade and review are missing. Consequently `chunked` contributes two of 35
graded candidates while each other task contributes three. No hidden outcome is imputed.
With zero observed Codex hidden failures, reviewer sensitivity is undefined.

## Statistical interpretation

The [release calculations](../src/agent_reliability/analysis/release_stats.py) supplement
the [archived analysis](../src/agent_reliability/analysis/summarize.py) without altering
its outcomes. The following checks describe uncertainty under different assumptions.

- **Task resampling.** Draw 12 task IDs with replacement from sorted IDs, carrying together
  all eligible repetitions for each selected task. Use 5,000 draws with Python's
  `Random(20260927)` and take sorted values at zero-based indices 125 and 4,874.
  The historical analysis rounds each resampled rate to three decimals. For the
  added-time ratio the release sums integer milliseconds across whole task clusters,
  including failed calls, before dividing. These ranges describe variation under
  reweighting these tasks. An all-zero sample yields [0, 0] under every resampling,
  so that interval gives no information about unseen failures.
- **Binomial reference calculations.** Under independent trials with a common event
  probability, two-sided 95% Clopper–Pearson intervals invert binomial tails of 0.025
  each. For zero events in `n` trials, the separate one-sided 95% upper limit solves
  `(1 − p)^n = 0.05`. This gives 8.2% for 35 hypothetical independent episodes and
  22.1% for the 12 first repetitions under independent task sampling. Repetitions
  share prompts and tests, some outputs are byte-identical, and tasks were selected
  deliberately. Neither limit establishes a population bound.
- **Matched first repetitions.** Pair by task ID and check the coder prompt hashes.
  On the 12 pairs, both candidates pass hidden tests in ten pairs and only Codex
  passes in two. Conditional on two discordant pairs and exchangeable labels, the
  exploratory two-sided exact sign test gives `2 × (1/2)^2 = 0.50`. Dates, CLI
  versions and execution environments differ. Allocation was not randomized, so a
  causal coder effect cannot be isolated.

## Resource accounting

For time and tokens separately, divide the sum for review and revision by the sum
for coding to obtain **additional overhead**. Add one for the **total multiplier**.
The primary ratio includes retries and the ungraded episode. `complete_only` removes
that entire episode. Retried calls and malformed calls overlap. Summed CLI elapsed
time excludes verification and setup between calls.

Claude tokens include input, cache creation, cache reads and output. Codex totals use
input plus output, counting cached input and reasoning output once. Token definitions
and tokenizers may differ across providers. The [release metrics](../results/release/metrics.json)
sum reported list costs before rounding and give coverage by role. The original
Claude summary rounded running role totals to six decimal places. The Codex study
rounded each reported call to six places before aggregation. Its 42 coder calls lack
prices, so a total dollar cost is unavailable. CLI list costs do not measure payments.

## Reproduction boundaries

The [release verifier](../src/agent_reliability/analysis/release.py) checks frozen
inputs, the [episode ledger](../results/release/episodes.csv), reconstructed prompts,
workspace commits and archived metrics. The [audit](../results/release/audit.json)
supports isolation at the harness boundary. Prompt hashes cannot establish all
provider-side context. The September audit corrected an initial false alarm about
zero-valued server-tool counters and subsequently recorded raw trace availability.
Its [historical record](../results/runs/20260927T192610Z-26ffea4d/protocol_audit.json)
reports no missing files at that time. Those private streams are absent here.
The [November receipt](../results/release/raw_audit.json) records checks on local
private traces. Only holders of those files can independently repeat that step.
See the [README](../README.md) for offline verification and optional code replay.
