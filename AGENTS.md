# agent-skills — project instructions

This repository is a public collection of installable agent skills. Each published skill is one top-level directory containing a `SKILL.md`. Most skills are prose only. A skill may also ship code in `scripts/` with tests in `tests/`; `scout-research` is the first.

Two top-level directories are **not** published skills:

| Directory | What it is |
| --- | --- |
| `tools/` | Development tooling (the CRAP collector in `tools/crap/`). Never installed with a skill. |
| `skills/` | The project verification skill, `skills/verify-agent-skills/` (see [Verification skill](#verification-skill)). |

## Rules that always apply

- **The repository is public.** Never commit a credential, webhook address, routine id, Slack channel id, or text copied from planning documents. Refer to secrets only by variable name.
- **Agents never read, print, set or pass a secret**, and never send a live request to an external service from tests or Make targets. Tests run offline.
- **Do not rewrite existing skill directories.** Lint and format tools are scoped to the Python locations listed under [Commands](#commands); they never touch `SKILL.md` prose.
- **Commits, pushes, installing a skill anywhere, and any global or system install each need the user's explicit authorization.** Project-local `.venv` installs through `make setup` are approved.
- Report progress and review findings in conversation by default. Do not create extra agent-authored Markdown progress logs, status reports, review reports, or ledgers in `docs/`, `docs/reviews/`, or elsewhere in the checkout. Such process records need explicit permission or the agreement approved during Setup and belong under the approved external `ARTIFACT_DIR`. Normal build outputs, coverage, caches, logs, tool-generated reports, and owned temporary files may use standard project/tool locations without a separate artifact agreement. Permission to implement or review is not blanket permission to create additional process documents.

The three planning documents are expected outputs of Planning, and the verification skill with its feature map is a required output of Coding; neither is a prohibited extra report.

## Development process

Work follows the six-stage process in the `devproc` library (process root on the maintainer's machine: `~/proj/devproc`, canonical text in its `process.md`; in Claude Code it is the `devproc` plugin, started with `/devproc:development-process`). Verification profile: **default** (`shared-verification-v1` is not adopted).

| Stage | Owner | Responsibility in this project |
| --- | --- | --- |
| Planning | planner | Writes the three planning documents. Nobody else edits them. |
| Setup Tooling | coder | Configures the tooling, Makefile and this file. Does not implement features. |
| Coding | coder | Implements stories with a meaningful test for every acceptance criterion, applies `code-simplifier`, creates or maintains the verification skill, and must pass `make test`, `make lint`, `make static-analysis` and `make format-check` on the final candidate. Remediation after review uses the same four gates. |
| Reviewing | reviewer | Independently checks the exact candidate through all six Stage 5 checks: code review, acceptance-criterion test evidence, CRAP (`make quality-crap`), verification-skill relevance, running the verification skill, and `make dependency-audit`. Reviewers verify; the coder makes every fix. |
| Deployment | infra | Only with separate authorization. Installing a skill is outside any increment unless the user says otherwise. |

Keep the harness capabilities the process needs available, and keep the five role agents (`coder`, `infra`, `planner`, `researcher`, `reviewer`) enabled whenever an agent session is running. In Claude Code they appear as `devproc:<role>`, and stage skills as `devproc:<name>`.

This repository publishes its own copies of `code-simplifier`, `pr-code-review` and `rate-userstories` as skills. Those directories are products, not the process's stage skills. For process work, read the stage skill at the absolute `SKILL.md` path given in the brief.

Claude Code loads these instructions through `CLAUDE.md`, which contains only `@AGENTS.md`. There is no project `.claude/settings.json`; none has been approved.

### Planning documents (`PLANNING_DIR`)

Planning documents for this repository are kept **outside the checkout** and are never copied into it or committed.

- Rule: one directory per increment at `~/.local/state/agent-workflows/<project-key>/planning/<increment>/`. `<project-key>` identifies this checkout: its directory name, a dash, then its absolute path with every `/` written as `-`. The parent brief names the increment and the resolved absolute path; do not find the current increment by scanning directories.
- Current increment: `scout-research`, at `~/.local/state/agent-workflows/<project-key>/planning/scout-research`.
- Paths in this file are written with `~` because the repository is public. Every brief carries the resolved absolute paths; use those, not a path you expand yourself.
- Fixed filenames: `specification.md` (source of truth), `user-stories.md` and `build-plan.md` (both derived from it and kept aligned with it).
- Access: read-only for every role except the planner during authorized Planning. A requirement change or conflict goes back to Planning through the parent, and Coding on the affected work waits until all three documents agree.
- Resolve the directory and file paths canonically, including symlinks. Reject a document path that escapes the planning directory, and stop if paths or access change during a task.
- Planning documents are source inputs, not generated artifacts. Artifact cleanup must never write to or remove them.

### Outputs, artifacts and process records

Normal tool outputs stay in their standard project-local places and are git-ignored:

| Output | Location |
| --- | --- |
| Python environment | `.venv/` |
| Tool caches | `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `__pycache__/` |
| CRAP run directories (coverage data, test log, machine reports) | `coverage/crap-run-<UTC time>-<pid>/`, or `coverage/<name>` with `OUTPUT=` |
| Dependency-audit export of the lockfile | `build/dependency-audit/requirements.txt` |

Make output variables: `OUTPUT` (new CRAP run directory, must resolve inside `coverage/`) and `RUN` (existing CRAP run directory). No Make variable redirects output to `ARTIFACT_DIR`; to retain a CRAP run externally, copy the finished run directory into the run's `ARTIFACT_DIR/crap/`.

Process records and externally retained evidence use the approved external root:

- Root (stable parent of all runs): `~/.local/state/agent-workflows/<project-key>/`
- One sub-directory per run is the `ARTIFACT_DIR`. The parent allocates it and gives its absolute path in each brief. Current run: `~/.local/state/agent-workflows/<project-key>/20261224-scout-research-r1`.
- Approved record classes: review ledgers, in the run's `reviews/` sub-directory, kept across review rounds; and evidence explicitly selected for external retention, in the matching sub-directory (`crap/`, `verification/`, `logs/`, `scratch/`).
- `planning/` sits beside the run directories and is not an artifact directory.
- Validate every external destination canonically (including symlinks and the nearest existing ancestor of a new path): it must be inside the assigned run directory and outside the checkout. Access to the root does not allow writing to, or changing, another run.
- Retention and cleanup: no expiry has been set. Run directories and ledgers are kept until the user removes them. Agents do not prune or delete runs; they may remove only their own disposable files under a run's `scratch/`.

## Tooling

- **Language:** Python. Skill scripts use the standard library only and must run on Python 3.10 or newer. Development tooling runs on Python 3.12 (`.python-version`).
- **Environment:** [uv](https://docs.astral.sh/uv/) (verified with 0.7.3; `pyproject.toml` requires `>=0.7.3`). `pyproject.toml` declares no runtime dependencies; every tool is an exact `==` pin in the `dev` dependency group and `uv.lock` records the full closure with hashes.
- **Pinned tools:** pytest 9.2.0, pytest-cov 7.1.0, coverage 7.18.0, ruff 0.17.8, mypy 2.5.0, bandit 1.9.4, pip-audit 2.10.1, radon 6.0.1.
- **Language server:** none configured; optional for this process.

`make setup` (`uv sync --locked`) is the only target that installs anything, and only into `.venv`. Every other target first checks that `.venv` matches `uv.lock` (`uv sync --locked --check`) and fails with a message instead of installing. Tools run with `uv run --no-sync`, so no validation target changes sources, `pyproject.toml` or `uv.lock`. The Makefile removes `SCOUT_WEBHOOK_TOKEN` and `SCOUT_WEBHOOK_URL` from the environment of everything it starts.

### Commands

Run from the repository root.

| Target | What it runs | Notes |
| --- | --- | --- |
| `make help` | Lists the targets and the Python locations currently checked | |
| `make setup` | `uv sync --locked` | Creates or refreshes `.venv` |
| `make build` | `format-check`, `lint`, `test` | There is no compile step |
| `make test` | `pytest tools/crap/tests <skill>/tests` | Offline. Fails if a skill has `scripts/*.py` but no `tests/` |
| `make lint` | `ruff check` | Rules `E, F, W, I, B, UP, SIM, RUF`, line length 100; targets Python 3.10 for skills and 3.12 for `tools/` (`tools/ruff.toml`) |
| `make static-analysis` | `mypy` then `bandit` | See below |
| `make format` | `ruff check --select I --fix`, `ruff format` | **Edits source files** |
| `make format-check` | `ruff format --check` | Changes nothing |
| `make dependency-audit` | `uv export --locked …` then `pip-audit --strict --disable-pip --require-hashes -r …` | Reviewing only; needs network |
| `make quality-crap-test` | `pytest tools/crap/tests` | Tests the collector, not the product |
| `make quality-crap [OUTPUT=coverage/<new>]` | `python -m crap_tool collect` | Reviewing; fails at CRAP >= 30 |
| `make quality-crap-report RUN=coverage/<existing>` | `python -m crap_tool report` | Rebuilds reports; reruns no tests |

**Scope.** The Makefile variable `CODE_SKILLS` (currently `scout-research`) lists the skills that ship code. Lint and format cover `tools/`, each listed skill directory and `skills/verify-agent-skills/` when they exist; no other directory is ever linted or reformatted. Until a listed skill has code, each target prints a `note:` saying so and checks the tooling only. When another skill gains code, add it to `CODE_SKILLS`, to `pythonpath` in `pyproject.toml`, and to the CRAP profile.

**Static analysis.** `mypy --strict` on `tools/crap/crap_tool` and on each skill's `scripts/` (skill scripts are checked as Python 3.10 code); non-strict `mypy` on tests. `bandit -r` on the tooling source and each skill's `scripts/`, with default rules and no configured skips; test directories are not passed to bandit. Any new suppression needs the user's approval and a stated reason; the current ones are listed below. Pyright and Semgrep are not used.

| Suppression | Rule | Reason | Status |
| --- | --- | --- | --- |
| `scout-research/scripts/scout_request.py`, `import subprocess` | B404 | The script must run one fixed command, `/usr/bin/security`, to read the Keychain | Approved by the user, 2026-12-24 |
| `scout-research/scripts/scout_request.py`, `subprocess.run` in `_read_keychain` | B603 | Absolute program path, fixed argument list of constants, no shell | Approved by the user, 2026-12-24 |
| `tools/crap/crap_tool/collect.py`, `import subprocess` | B404 | The collector runs the pinned pytest and reads git state | Approved by the user, 2026-12-24 |
| `tools/crap/crap_tool/collect.py`, two `subprocess.run` calls (`_git_state`, `_run_tests`) | B603 | Resolved executable, fixed argument list, no shell | Approved by the user, 2026-12-24 |

The approvals cover only the markers listed above. No other rule, marker, bandit setting, threshold or scan path is approved.

**Dependency audit.** Input: the whole of `uv.lock` (every package is a development tool; skills have no dependencies), exported with hashes and audited without dependency resolution. Advisory source: PyPI, queried live, so package names and versions are sent to `pypi.org`. A finding, a failed lookup and an out-of-date lockfile all fail the target. It never upgrades anything and is not part of `make build` or any Coding gate.

## CRAP policy

**Every function in the measurement scope must have an unrounded CRAP score strictly below 30. Exactly 30 fails. There are no exclusions, no baseline and no ratchet.** There is no existing debt.

| Item | Setting |
| --- | --- |
| Profile | `python-coveragepy-branch-v1`, component `scout-research`, in `tools/crap/profile.toml` |
| Production scope | every `def` and `async def` in `scout-research/scripts/*.py`, including nested functions, methods and files no test imports |
| Not scored | test code; `SKILL.md` prose; module-level code outside any function (listed in the report as `unscored_regions`) |
| Test run | one complete run of `pytest scout-research/tests` (the tests are offline) under pytest-cov, with a filtered environment and a private `HOME` |
| Coverage basis | coverage.py **branch** outcomes that coverage.py assigns to the function's own region (JSON report format 3) |
| Declared fallback | `statement-fallback`: for a function with no branch outcomes at all, executed statements / statements. Recorded per function, never labelled as branch coverage |
| Complexity | `radon-cc-own-v1`: radon cyclomatic complexity of the function's own body; nested `def`s are scored separately; lambdas and comprehensions count toward the enclosing function |
| Formula | `C² × (1 − covered/total)³ + C`, computed as an exact fraction |
| Exclusion pragmas | disabled (`# pragma: no cover` and `# pragma: no branch` have no effect); any excluded line makes the run invalid |
| Unsupported | a function whose body starts on the `def` line; a function with no measurable statement. Both make the run invalid rather than being skipped |

Collector exit codes (`python -m crap_tool`; Make reports any failure as its own error): `0` valid and every function below 30; `1` invalid or incomplete measurement, from which nothing may be concluded; `2` valid measurement with at least one function at 30 or more. `BASELINE=` is refused.

A run is invalid when tests fail, no test passes, sources or tests change during collection, a function cannot be matched to exactly one coverage region, or nothing matches the scope. `make quality-crap-report` refuses a run whose inputs, raw artifacts, profile, policy or tool versions no longer match its manifest. A run directory contains `manifest.json`, `pytest.log`, `results.json`, `coverage/`, `report.json` and `functions.csv`.

Limits to keep in mind: branch coverage does not see decisions inside one line (conditional expressions, `and`/`or`) or exception paths, and coverage shows execution, not assertion strength. A passing score never replaces a test for an acceptance criterion.

Implementation map: `tools/crap/crap_tool/` — `scoring.py` (formula and gate), `inventory.py` (functions and complexity), `provider.py` (coverage report validation), `measure.py` (join and report), `collect.py` (test run, manifest, regeneration), `fsio.py` (hashes and run-directory ownership), `profile.py`, `pytest_recorder.py`, `cli.py`. Its regression tests and a real-provider fixture project are in `tools/crap/tests/`.

## Verification skill

- Path: `skills/verify-agent-skills/SKILL.md`. It is not a published skill and is not registered with any harness: read the file directly.
- Feature map: `skills/verify-agent-skills/features/` (`README.md` is the index; one file per user-facing feature).
- Owned helpers: `skills/verify-agent-skills/scripts/run_with_stub.py` (runs the sender as a real process against a loopback stub with fake values) and `scan_candidate.py` (looks for text that must not be published). Both are linted and format-checked; neither is installed with any skill.
- Evidence: `build/verification/<journey>.json`, git-ignored.

| Feature file | Covers | Status |
| --- | --- | --- |
| `send-request.md` | Sending one request and every exit code | Offline journeys exercised in Coding |
| `readiness-check.md` | `--check`, the profile refusal, the real-Keychain readiness check | Exercised in Coding |
| `publication-safety.md` | No secret in output or in the repository | Exercised in Coding |
| `find-brief.md` | The live request and reading the brief in Slack | Run once on 2026-12-24 with the user's authorization; observations are in the file. Each further run needs a new authorization |

Created in Coding for the `scout-research` increment with the process's `create-verification-skill` skill; later increments keep it current with `maintain-verification-skill`. It describes how to verify behaviour from the approved requirements, states what it does and does not cover, and grants no installation, deployment or live-request authority.
