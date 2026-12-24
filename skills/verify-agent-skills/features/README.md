# agent-skills verification map

Read this index before driving anything, then use the matching feature file as the recipe. The index and recipes are maintained source. Results of a particular run are evidence, not part of the map.

## Baseline preconditions

- You are at the repository root, on the candidate your brief names.
- `make build` exits 0.
- The doctor checks in `../SKILL.md` are healthy.
- Offline journeys need no network, no Slack and no stored secret. The harness supplies a fake token and a loopback URL.
- The real-Keychain readiness check and the live journey need the user's two Keychain items to exist. Only the user stores them.
- The live journey needs the user's authorization for exactly one live request, plus Slack tools that can read `#research` in the Stacking Turtles workspace.

## Driving conventions

- Treat every command as literal. Run from the repository root.
- Drive the sender only through `skills/verify-agent-skills/scripts/run_with_stub.py`, except for the two documented commands that send nothing: `--help` and the real-Keychain `--check`.
- Never run `scout_request.py --topic ...` directly. On a configured machine that is a real, costly request. The only exception is the one authorized request in `find-brief.md`.
- Give every journey its own `--journey` name; it names the evidence file.
- Pass `--expect-exit` and `--expect-requests` on every run so the harness can fail loudly.
- Journeys are independent. Each starts from a clean temporary home and working directory.

## Proof and skip reporting

- Proof for an offline journey is its evidence document: the arguments, the exit code, both output streams, and what the stub received.
- A harness `verdict` of `pass` covers only the expectations you passed. Compare the rest of the document with the recipe.
- `leaked`, `new_files` and `response_body_printed` must be empty or false in every journey.
- Report a journey you could not run with the command you attempted and the unmet precondition.
- Do not report the live journey as verified from offline evidence, and do not report the installed location as verified from the checkout.

## Feature entry contract

Each feature file has an H1 title, one paragraph describing what the user sees, then exactly four H2 sections in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with <harness>`, `Gotchas`.

## Features

- [Send a research request](./send-request.md) covers the request body, the reference tag, every exit code, the retry rule and the profile refusal. Offline.
- [Readiness check](./readiness-check.md) covers `--check` in every state, including the real Keychain on a configured machine.
- [Publication safety](./publication-safety.md) covers secrets staying out of the program's output and out of the public repository.
- [Find the brief in Slack](./find-brief.md) covers one live request and reading Scout's brief. Every run needs the user's authorization. Observed once, on 2026-12-24; the file records what was seen.

## Unmapped scope

- Installing `scout-research` into a harness skills directory and running it from there. It is outside the current increment and needs its own authorization.
- Use from the other two Claude Code profiles with their real configuration directories. The refusal is driven offline with a temporary home only.
- Platforms without the macOS Keychain.
- Every other skill directory in this repository. They are prose only and have no runnable surface.
