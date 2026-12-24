---
name: verify-agent-skills
description: Verify the agent-skills repository's code-bearing skills through their real user-facing paths. Covers the scout-research sender command line (offline, against a local stub), its readiness check, publication safety of the repository, and the one live Scout-to-Slack journey that needs the user's authorization. Use when checking a candidate before review or after a fix.
---

# Verify agent-skills

This is the project verification skill for the `agent-skills` repository. It is not a published skill and no harness loads it automatically: read this file and the feature map directly.

It tells you how to prove, from outside, that a candidate behaves as its approved requirements say. Automated tests (`make test`) are a precondition, not the proof: the journeys here start the real program the way an agent or the user would.

## Scope And Contract

| Item | Value |
| --- | --- |
| Product covered | The `scout-research` skill: `scout-research/SKILL.md` and `scout-research/scripts/scout_request.py` |
| Surfaces | A command line run with `python3`; written instructions an agent follows; Slack, read with the agent's own Slack tools |
| Expected outcomes come from | The increment's accepted specification and user stories. They live outside the checkout, in the planning directory named in your brief. Never copy them here |
| Feature map | `skills/verify-agent-skills/features/` — start at `README.md` |
| Supported environment | macOS, Python 3.10 or newer on `PATH` as `python3`, the project environment from `make setup` |
| Not covered | Other skills in this repository (prose only, nothing to run); installing a skill into a harness; non-macOS secret stores |

Full verification means every journey in every feature file. Targeted verification means the feature files touched by the change, plus `publication-safety.md` whenever any committed file changed.

Judge results against the expected results written in the feature files. If the program disagrees with them, report a defect. Do not edit an expected result to match the program.

## Authority And Hard Limits

This skill grants no authority. In particular:

- **Never run `scout_request.py` with `--topic` directly**, with one exception: the single authorized request in `features/find-brief.md`. On a configured machine a direct run sends a real request, and every accepted request costs a full research run. Offline journeys go through `run_with_stub.py`, which makes the real webhook unreachable.
- The live journey in `features/find-brief.md` needs the user's authorization for exactly one live request, relayed in your brief. Without it that journey is blocked: report it as not run, never as passing.
- Never read, print, set or pass the real webhook token or URL. Do not run `security find-generic-password` yourself.
- No installs, commits, pushes or harness configuration changes.

## Launch

There is no server and no compile step. From the repository root:

```bash
make build
```

This runs `format-check`, `lint` and `test`. Ready means it exits 0. If it reports that `.venv` is missing or stale, the fix is `make setup`, which installs into `.venv` only; that is approved for this project.

Each journey is a short-lived process, so there is nothing to tear down between journeys.

## Doctor

Run these before driving, and again after any surprising result. All are read-only.

| Check | Command | Healthy result |
| --- | --- | --- |
| Candidate identity | `git rev-parse HEAD` and `git status --short` | The revision and working-tree state your brief names |
| Interpreter | `python3 --version` | 3.10 or newer |
| Offline suite | `make test` | Exit 0, no failures |
| Sender is present | `python3 scout-research/scripts/scout_request.py --help` | Exit 0; lists `--topic`, `--context`, `--focus`, `--check` |
| Harness works | `python3 skills/verify-agent-skills/scripts/run_with_stub.py --journey doctor --expect-exit 0 --expect-requests 0 -- --check` | Exit 0; `"verdict": "pass"` |

`--help` and the harness command send nothing and read no secret.

## Drive

Open `features/README.md`, pick the feature, and follow its recipe literally. Offline recipes use one command per journey:

```bash
python3 skills/verify-agent-skills/scripts/run_with_stub.py --journey <name> [stub options] \
  [--expect-exit N] [--expect-requests N] -- <arguments for scout_request.py>
```

The harness starts a stub webhook on the loopback interface, starts the real sender as a child process, and reports what both sides saw.

## Evidence

Each harness run prints one JSON document and saves it as `build/verification/<journey>.json` (`build/` is git-ignored). It records:

- the action: the arguments given to the sender and the profile setting;
- the result: `exit_code`, `stdout`, `stderr`, `seconds`;
- the required side effect: every request the stub received (method, content type, whether the path and bearer value were the configured ones, and the decoded body);
- effects that must not occur: `leaked` (the fake token, URL or path in the output), `response_body_printed`, `new_files` in the child's home and working directory, and `redirect_target_requests`;
- `failures` and a `verdict` of `pass` or `fail` against the expectations you gave.

The harness exits 1 when any expectation failed. A `pass` only covers what you asked it to expect, so also compare the document with the recipe's expected result.

For the live journey the evidence is what you observed, reported in conversation: the script's output line, the matching Slack message's timestamp and where the tag appears. Do not paste the brief's full text into a file in the checkout.

## Cleanup

The harness stops its own stub servers and removes its temporary home and working directory when the child exits. It starts nothing else. Evidence files stay in `build/verification/` until you delete them; delete only the ones you created. Never stop a process you did not start.

## Helpers

| Helper | Use | Needs |
| --- | --- | --- |
| `scripts/run_with_stub.py` | One offline journey of the sender against a loopback stub. `--help` lists the options | Python 3.10+, standard library |
| `scripts/scan_candidate.py` | Looks through every tracked and untracked (not ignored) file for text that must not be published | Python 3.10+, `git` |

Both are executable and are checked by `make lint` and `make format-check`.

## What Has Been Proved

Record of the creation run (Coding stage, `scout-research` increment). A later run proves only what it re-drives.

| Journey group | Status |
| --- | --- |
| Offline sender journeys in `send-request.md` | Driven through `run_with_stub.py`; all matched |
| Readiness journeys in `readiness-check.md`, including the real-Keychain check | Driven; all matched |
| `publication-safety.md` | Driven; clean |
| Live journey in `find-brief.md` | Run once by the parent session on 2026-12-24, after the creation run, with the user's authorization. The brief was found by its tag, by the parent and by a sub-agent. `find-brief.md` records what was seen. Running it again needs a new authorization |
| Installing the skill and running it from the installed location | Not mapped. Outside the increment; needs its own authorization |
| A real HTTPS connection | Exercised only by the one live request. Offline journeys use loopback HTTP |
