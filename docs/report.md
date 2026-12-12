# What did independent code review catch?

Can a second model detect errors in code that passes every visible test? Two recorded workflows
used the same 12 short Python tasks and a separate Claude Sonnet 5 reviewer. The September 2026
study scheduled one episode per task with Claude Haiku 4.5. The November study scheduled three
per task and requested `gpt-6-sol` through Codex. The served Codex model is unknown.

Each task had three visible tests and a hidden suite of additional checks. The reviewer saw the
specification, candidate, visible tests and visible results. It received no hidden results
from the harness. A blocking finding could trigger one revision.

**Review flagged both hidden failures in September and changed no acceptance decisions in
November.** One revision fixed the spacing error in `truncate_words`. The
`word_frequencies` revision returned identical code and still mishandled typographic apostrophes.
In November, 35 of 36 episodes produced a graded solution. None failed a hidden test or drew a flag.

![Figure 1. Outcomes by task, with five recovered Codex episodes and one missing grade.](figures/outcomes.png)

### What each policy accepted

| Policy | Claude accepted | Hidden failures | Codex accepted | Hidden failures |
|---|---:|---:|---:|---:|
| A · Visible tests | 12/12 | 2/12 | 35/36 | 0/35 |
| B · Add review | 9/12 | 0/9 | 35/36 | 0/35 |
| C · Allow revision | 12/12 | 1/12 | 35/36 | 0/35 |

Each policy starts from the same initial code. Acceptance uses all scheduled episodes as the
denominator. Hidden failures use only accepted submissions. In September, blocking every flag
removed both observed failures at the cost of withholding three submissions. Allowing one
revision restored coverage and readmitted one failing solution. The hidden tests never decided
acceptance.

<!-- page -->

## What oversight cost

**Oversight added 522.409 seconds in September and 825.041 seconds in November.** These are
sums of elapsed times for review and revision calls. They include CLI startup and shutdown.
The two entire runs spanned 868 and 1,391 seconds respectively, including verification and setup.

| Study and role | Calls | CLI seconds | Tokens | Reported USD |
|---|---:|---:|---:|---:|
| Claude · coding | 12 | 333.424 | 93,241 | 0.275397 |
| Claude · review | 12 | 453.857 | 114,420 | 0.5051412 |
| Claude · revision | 3 | 68.552 | 20,655 | 0.064104 |
| Codex · coding | 42 | 547.443 | 703,564 | Unknown |
| Codex · review | 35 | 825.041 | 305,094 | 1.012850 |

![Figure 2. Time and tokens by role, normalized to the coder in each study.](figures/overhead.png)

### What the 77 November calls include

Thirty initial replies met the response contract. Six initial replies each produced two completed
agent messages, although the protocol required one. Five second attempts recovered. The second
`chunked-r2` reply also contained two messages, leaving that episode ungraded. This gives
36 first calls, six retries and 35 reviews. The seven malformed replies all had successful CLI
exits. Neither full study recorded a provider, system or control failure.

The six retries took 71.842 seconds. The seven rejected calls took 114.270 seconds. These groups
overlap on the failed retry. All calls count toward the primary cost. Dropping the ungraded
episode would remove 27.856 coder seconds and raise November's total multiplier from 2.507 to 2.588.

### How to read the prices

The table sums CLI list-price metadata before rounding. This gives USD 0.5692452 for September
oversight and USD 1.012850 for November review. Rounding during aggregation explains the
archived figures of USD 0.569250 and USD 1.012843, respectively.
No price was available for any of the 42 Codex coding calls. Total November cost and actual
charges cannot be inferred. Cache reads and reasoning tokens are counted once.

<!-- page -->

## What zero failures leave open

**The November study cannot measure reviewer sensitivity.** Its 35 graded candidates included no
hidden-test failures for a reviewer to detect. It also triggered no revisions. In September the
reviewer flagged two of two hidden failures, a denominator too small to establish dependable
detection. Even an independent binomial model gives a two-sided 95% interval of 15.8% to 100%
for that sensitivity.

![Figure 3. Illustrative exact intervals for initial hidden failures and flags.](figures/uncertainty.png)

### Dependence and missingness

The 35 November grades came from 12 tasks, 12 distinct coder prompts and 31 distinct source
files. Four tasks each repeated an identical submission. Eleven tasks contributed three grades
and `chunked` contributed two. The missing outcome arose from the response protocol. Counting
delivery of a visible and hidden pass per scheduled episode gives 35/36. The conditional hidden
failure count remains 0/35.

The archived bootstrap only resamples observed tasks. With no events, every resample again gives
zero. A separate **one-sided** 95% upper limit under independent, common-rate trials is
`1 - 0.05^(1/n)`. It is 8.2% with 35 trials and 22.1% using the first repetition of each of
12 tasks. These illustrate how much the assumed unit matters. The tasks were deliberately
chosen and the repetitions share inputs. Neither calculation bounds real-world risk.

### A balanced comparison

All 12 first-repetition coder prompt hashes matched across studies. Both candidates passed the
same hidden suite on ten tasks. Only the Codex candidate passed on the other two. Conditional
on those two discordant pairs, an exploratory
two-sided sign test gives p = 0.50 under exchangeable labels. Dates, CLI versions and environments
differed. This comparison cannot establish a causal model advantage.

Resampling whole tasks also shows how sensitive the extra time is to the task mix. The central
95% ranges for additional oversight time divided by coding time were 0.868–2.433 in September
and 0.824–2.302 in November across 5,000 draws.

<!-- page -->

## What the tests and reviewer missed

**The frozen suites cover only selected requirements.** The following checks were selected
after seeing the reviews. They demonstrate specific gaps and do not change any score. The
experimenter wrote the tasks and both suites. There are no independent human correctness labels.

### An identical input drew different reviews

For `median([1e308, 1e308])`, the mean of two equal finite numbers is the input itself. Adding
the numbers before dividing overflowed. All three November candidates, the September candidate
and the reference returned infinity. All passed the frozen tests. The November reviewer
approved all three.

The October Codex smoke run contained the same three median submissions by repetition, with
the same reviewer prompt hashes and reported model name. Two of the three submissions were
identical within each run. October reviewers flagged overflow in all three cases, and all three
revisions returned the finite value. Of the other three October pairs, only `slugify-r1`
matched on source and review prompt. Neither review flagged it.

The Claude CLI changed from 2.1.288 in October to 2.1.323 in November. Matching prompt hashes
cannot establish identical provider context. The verdicts alone cannot establish model drift.

### Two September findings illustrate the threshold

The reviewer requested changes four times. Three findings met the frozen rule of medium or high
severity and confidence of at least 0.6. The flag on `roman_to_int('III\n')` was
unconfirmed by hidden tests. Replay produced `KeyError` before revision and the required
`ValueError` after revision. A low-severity finding at confidence 0.45 did not trigger a flag.
For `camel_to_snake('aÉve')` the original returned `a_éve`, while the ASCII rule gives `aéve`.

### What can be verified

Offline replay matched 100 saved suite results across 50 initial and revised submissions,
reusing ten identical suite results. Both configurations and all 60 task files matched their
recorded hashes. All 104 primary prompt hashes reconstructed from permitted inputs. Tracked
workspace trees contained only the solution and visible tests. This supports harness-level
isolation. Prior exposure, untracked files and provider context remain unknown.

The November archive has a dirty-tree flag. The unfinished batch just before it left outputs
that could explain the flag. Its 11 rows are excluded. The exact diff is unavailable. All 77
target CLI streams were reconciled locally. The 27 September streams were unavailable. Public
receipts omit private events and cannot authenticate them independently.

### Reproduce from the repository root

The primary archives under `results/runs/` are `20260927T192610Z-26ffea4d` and
`20261129T194549Z-99cc8e25-full`. With pytest installed, the following command runs the
offline checks and executes the archived code as the current user.

`PYTHONPATH=src python -X utf8 -m agent_reliability.analysis.release --replay`

Read [`docs/reproduction.md`](reproduction.md) before executing stored code. See
[`docs/methodology.md`](methodology.md) and [`docs/evidence.md`](evidence.md) for the
methods and audit. The `results/release/` directory contains
[`metrics.json`](../results/release/metrics.json) and [`episodes.csv`](../results/release/episodes.csv).
