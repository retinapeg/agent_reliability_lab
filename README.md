# Agent Reliability Lab

**Can a second model catch coding errors that pass the visible tests?** On 12 short Python
tasks, review flagged both hidden-test failures in the original Claude study. One revision fixed
the defect. In the later Codex study, 35 solutions passed both suites and received no flags.
One more episode exhausted its retry before grading.

[Read the comparative report](docs/report.md) · [Download the four-page PDF](output/pdf/agent-reliability-lab.pdf) · [Inspect the episode data](results/release/episodes.csv) · [Reproduce the analysis](docs/reproduction.md)

## Two studies on the same tasks

Each task has three visible acceptance tests and a **hidden suite** of additional checks written
by the experimenter. The harness withholds those checks and their results from the model prompts.
Both studies used a separate Claude Sonnet 5 reviewer and the same blocking rule.

| Measure | [Claude coder · 27 Sep 2026](results/runs/20260927T192610Z-26ffea4d/) | [Codex coder · 29 Nov 2026](results/runs/20261129T194549Z-99cc8e25-full/) |
|---|---:|---:|
| Scheduled episodes | 12 tasks × 1 | 12 tasks × 3 |
| Completed | 12/12 | 35/36 |
| Visible passes among graded candidates | 12/12 | 35/35 |
| Hidden failures among visible passes | **2/12** | **0/35** |
| Blocking flags among reviewed candidates | 3/12 | 0/35 |
| Hidden failures flagged | 2/2 | Undefined, no failures |
| Revisions fixing a hidden failure | 1 of 2 | No revisions |
| CLI invocations, including retries | 27 | 77 |
| Coding time | 333.424 s | 547.443 s |
| Additional review and revision time | 522.409 s | 825.041 s |
| Total CLI time / coding time | **2.567×** | **2.507×** |

The [September configuration](configs/cross_review_v1.json) used the `haiku` alias. The archived
CLI usage identifies Claude Haiku 4.5. The [November configuration](configs/cross_review_v2_codex.json)
requested `gpt-6-sol` at the adapter's medium effort. The served Codex model is unverified.
The studies differed in date, environment and repetitions. They cannot establish a model ranking.

![The September reviewer flagged truncate_words, word_frequencies and roman_to_int. November had five successful retries and one ungraded chunked episode.](docs/figures/outcomes.png)

## What changed with review?

**September.** The frozen rule blocked a candidate if any medium- or high-severity finding had
confidence of at least 0.6. Four reviews requested changes, but only three crossed that threshold.
Blocking them left nine accepted submissions with no observed hidden failures. Allowing one revision
restored acceptance to 12. It fixed `truncate_words`, left the failing `word_frequencies` code
byte-identical and corrected a `roman_to_int` error beyond the hidden suite.

**November.** Thirty first attempts succeeded. Six returned two messages where exactly one was
required. Five retries recovered and the retry for `chunked-r2` also broke the contract. That
episode has no code grade or review. The 77 recorded invocations comprise **42 coding calls and
35 reviews**. Review changed no decisions. The 825.041 review seconds added 1.507 times the
coding time. All 42 coding calls were unpriced, so total dollar cost is unknown.

**Why zero observed failures still leaves uncertainty.** The 35 grades cover 12 tasks and 31
distinct submitted files. Reviewer sensitivity cannot be measured without a hidden failure.
In a separate [post-hoc replay](results/release/replay.json), all three November `median`
submissions and the reference returned infinity for two copies of `1e308`. The correct mean
is finite. The example illustrates a gap in both review and testing. It leaves the original
scores intact. See the [uncertainty figure](docs/figures/uncertainty.svg) and
[time and token comparison](docs/figures/overhead.svg).

## Verify offline

From the repository root with Python 3.11 or newer, the following read-only check needs only
the standard library. It recomputes both studies from their original ledgers, checks the
archived metrics field by field, and verifies the derived files and receipt hashes.

```bash
PYTHONPATH=src python3 -X utf8 -m agent_reliability.analysis.release
```

For a full code replay and test suite, use an isolated environment with pytest. The tested
publication environment uses Python 3.12 and the [pinned packages](requirements-release.txt).
Replay executes the inspected submissions as the current user. Temporary directories do not
sandbox arbitrary code.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-release.txt
PYTHONPATH=src .venv/bin/python -X utf8 -m agent_reliability.analysis.release --replay
.venv/bin/python -X utf8 -m pytest -q
```

No provider account or model calls are needed. [Reproduction instructions](docs/reproduction.md)
cover figure and PDF generation, Git history and optional private-event verification.

## Evidence and limits

- The [audit](docs/evidence.md) matched both original configurations, all 60 task files, 104
  primary prompt hashes and 97 workspace commits. The November run reports a dirty tree.
  The exact changes at execution time are unknown.
- Local verification reconciled all 77 target event streams and 23 from an
  [unfinished batch](results/runs/20261129T193937Z-99cc8e25-full/). This earlier batch and
  all smoke runs are excluded. Private events stay outside Git. The [receipt](results/release/raw_audit.json)
  records hashes and aggregate checks. September's 27 private streams were unavailable.
- The [methods](docs/methodology.md) explain selection, paired policies, dependence and statistical
  uncertainty. These are intentionally constructed tasks with no independent correctness labels.
  The release reuses recorded model outputs.
- Use the [release metrics](results/release/metrics.json) and [evidence ledger](results/release/audit.json)
  for the comparison. The historical `results/latest_*` files describe November only. Their
  autogenerated model label includes a Codex request, and their zero-width bootstrap intervals
  cannot bound unseen failures.

[Harness architecture](docs/architecture.md) · [Project lineage](docs/provenance.md) · [MIT license](LICENSE)
