# Reproduce the release offline

Use a source checkout or an extracted source archive. Start in the directory containing
`pyproject.toml`, `src/` and `results/`. Keep LF line endings because the release checks file bytes.
Commands below use a POSIX shell. They do not invoke Claude, Codex, a pricing service or any API.

## 1. Verify the numbers without executing submissions

With CPython 3.11 or newer, no third-party packages are required for this step.

```bash
PYTHONPATH=src python3 -X utf8 -m agent_reliability.analysis.release
```

Success is exit code 0 with these counts. A missing or inconsistent input, unexpected protocol
outcome, mismatched archived metric or stale derived file gives a non-zero exit.

| Cohort | Completed | Initial hidden failures | Flags | CLI calls |
|---|---:|---:|---:|---:|
| Claude | 12/12 | 2 | 3 | 27 |
| Codex | 35/36 | 0 | 0 | 77 |

The [entry point](../src/agent_reliability/analysis/release.py) checks 105 inputs against
[SHA-256 digests](../results/release/inputs.sha256), including the frozen suites, configurations,
original run files and relevant execution code. It uses no Git state, raw streams or home-directory
prices by default. These checks assume a trusted release of the code and manifest. They detect
drift and cannot authenticate the original recording process.

The [archive checks](../src/agent_reliability/analysis/release_checks.py) reconcile starts, stages,
retries, source extraction, review parsing and workspace commits. They rebuild the historical
metrics with an empty price table and the original September cost schema. A [second implementation](../src/agent_reliability/analysis/release_stats.py)
computes the comparison from the JSONL records. The comparison excludes smoke and unfinished runs.
A separate check expects the three documented problems in the unfinished batch.

## 2. Replay grades and run tests

Use a fresh virtual environment to keep external pytest plugins out of grading. The publication
scripts were tested with CPython 3.12.14. The offline replay also ran on 3.13.15, matching the
November interpreter. The historical September interpreter was 3.11.5. The historical pytest
versions were not recorded.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-release.txt
export PYTHONPATH=src
export PYTHONUTF8=1
export MPLCONFIGDIR="$PWD/.venv/matplotlib"
.venv/bin/python -m pytest -q
.venv/bin/python -m agent_reliability.analysis.release --replay
```

Installing dependencies can require access to a package index. For an offline installation use
`--no-index --find-links /path/to/wheels` with a populated local wheel directory. For tests and
grade replay alone, pytest 9.2.0 and its dependencies suffice. No installation of the lab itself
is necessary. The harness tests use scripted responses.

**Execution boundary.** The original verifier runs saved Python code as the current user in
temporary directories. Review the pinned sources before replaying them. Use an isolated machine
for untrusted inputs. The default check in step 1 only reads data and reconstructs hashes.

[Replay](../src/agent_reliability/analysis/release_replay.py) compares test counts, failure counts,
errors, failing test names, exit codes, timeouts and pass indicators. It ignores machine-dependent
output tails and elapsed times. There are 47 initial submissions and three revisions. Their two
suites give 100 comparisons, of which ten reuse a result for identical code and suite paths.
The expected September failures are `test_multiple_spaces` initially and `test_apostrophes` both
before and after revision. There are no November suite failures. Success means reproducing the
failures as well as the passes. No new generation or review occurs.

Three diagnostic inputs from archived reviews run in separate Python processes after grading.
Their entries under `post_hoc_only` in [replay.json](../results/release/replay.json) never feed
the grader, decisions or statistical estimates.

## 3. Rebuild the comparison, figures and paper

The following commands use the environment from step 2. Only `--write` updates derived analysis
files. The two rendering commands without `--check` save the publication artifacts.

```bash
.venv/bin/python -m agent_reliability.analysis.release --write --replay
.venv/bin/python scripts/make_release_figures.py
.venv/bin/python scripts/make_release_report.py
.venv/bin/python -m agent_reliability.analysis.release
.venv/bin/python scripts/make_release_figures.py --check
.venv/bin/python scripts/make_release_report.py --check
```

The [figure source](../scripts/make_release_figures.py) uses the verified comparison and episode
ledger to produce [vector SVG and 300 dpi PNG figures](figures/). The [report builder](../scripts/make_release_report.py)
typesets [report.md](report.md) with the PNGs and embedded DejaVu fonts into the
[four-page PDF](../output/pdf/agent-reliability-lab.pdf). Rendering checks compare bytes.
Differences in fonts, compression or graphics libraries across platforms can change rendered
bytes even when the numeric checks match. The package versions used here are in
[requirements-release.txt](../requirements-release.txt).

## 4. Optional stronger checks

- **Local Git history.** Append `--history` to the release command in a full clone containing
  `35f1043`, `7b576ea`, `b602543` and `a3756dc`. It checks the handover diff, aliases,
  original September archive and grading inputs against local Git objects. The public archive
  check works without those objects.
- **Private November streams.** Append `--raw` only when both original November `raw/`
  directories are already present in their respective run directories. Missing, extra, altered
  or mismatched streams fail the check. The [raw validator](../src/agent_reliability/analysis/release_raw.py)
  regenerates a receipt in memory and compares it with [raw_audit.json](../results/release/raw_audit.json).
  The 77 target streams and 23 earlier streams have separate manifests. The September streams
  are unavailable. Keep all private events outside version control.
- **All three checks together.** A holder of the original streams and Git history can run
  `.venv/bin/python -m agent_reliability.analysis.release --history --raw --replay`.
  Without the corresponding flag the program verifies the saved receipt digest only, where
  applicable. A matching receipt cannot substitute for inspecting its private inputs.

## 5. Package a verified commit

From the root of a clean Git checkout, create a source archive with the report, figures,
inputs, tests and analysis. Use the commit directly so locally recovered streams and other
untracked files cannot enter the package.

```bash
TZ=UTC git archive --format=zip --prefix=agent-reliability-lab/ \
  -o "output/agent-reliability-lab-$(git rev-parse --short HEAD).zip" HEAD
```

Extract the archive into a new directory and run steps 1–3 from `agent-reliability-lab/`.
The archive excludes Git history, private events and the Python environment. The optional
`--history` and `--raw` checks therefore need other evidence as described in step 4.

## Reading the release files

| File | Interpretation |
|---|---|
| [audit.json](../results/release/audit.json) | Run identity, configuration hashes, environment, schedule, prompt and commit checks, and all six October-to-November smoke comparisons |
| [metrics.json](../results/release/metrics.json) | Per-study counts, resource totals, intervals, archived costs and bootstrap, plus the matched first repetitions |
| [episodes.csv](../results/release/episodes.csv) | One row per scheduled episode, keyed by run and episode IDs. Blank grades and flags indicate unmeasured outcomes. Acceptance is false for the ungraded episode. |
| [inputs.sha256](../results/release/inputs.sha256) | Pinned public files relative to the repository root |
| [raw_audit.json](../results/release/raw_audit.json) | Public digest and aggregate event evidence. No session identifiers or message contents. |
| [replay.json](../results/release/replay.json) | Exact grade comparison counts and separate exploratory examples |

The original archives under `results/runs/` and historical aliases under `results/latest_*`
remain unchanged. The ordinary `analyze` command rewrites summaries and can consult local
prices. Use the release command above for reproducible comparison. The ordinary `run` command
starts a new model experiment and is outside the release workflow.
