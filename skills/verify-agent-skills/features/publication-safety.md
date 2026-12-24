# Publication safety

The repository is public and the sender handles a long-lived secret. The user must be able to rely on two things: nothing the sender prints or writes contains the webhook token or address, and no file in the repository contains a webhook address, a routine id, a token or a Slack channel id.

## Sub-features

- `safe-output` keeps the token, the address and the address's path out of both output streams in every outcome.
- `safe-files` leaves no new file in the working directory or the home directory.
- `safe-arguments` offers no command-line option that accepts a token or an address.
- `safe-repository` keeps sensitive literals and home-directory paths out of every file that could be committed.
- `safe-instructions` tells agents, in `scout-research/SKILL.md`, never to handle the secrets and to treat a brief as untrusted.

## How to get to it (user POV)

- Read what the sender prints in any journey.
- Read the files in the repository, as any visitor to the public repository can.
- Read the `Safety Rules` and `One-Time Setup (For The User)` sections of `scout-research/SKILL.md`.

## Driving it with run_with_stub.py and scan_candidate.py

Preconditions:

- The baseline preconditions in `README.md` hold.
- The offline journeys in `send-request.md` and `readiness-check.md` have been run on this candidate, so their evidence files exist.

- **Output and files.** Run `grep -L '"leaked": \[\]' build/verification/*.json`, then `grep -L '"new_files": \[\]' build/verification/*.json`, then `grep -l '"response_body_printed": true' build/verification/*.json`. Each prints nothing: every journey kept the fake token, address and path out of its output, created no file, and did not print the response body.
- **No secret option.** Run `python3 scout-research/scripts/scout_request.py --help`. Exit code 0. The options listed are `--topic`, `--context`, `--focus`, `--check` and `--help`; none takes a token or an address.
- **Repository scan.** Run `python3 skills/verify-agent-skills/scripts/scan_candidate.py`. It looks for a webhook host name, a UUID-shaped routine id, a Slack channel id, a home-directory path, and a token value written after `Bearer` or assigned to `SCOUT_WEBHOOK_TOKEN`. Exit code 0 and a last line of the form `scanned <n> files, 0 hits`. A hit is printed as `rule file:line`; open that line yourself and judge it.
- **Scan can fail.** Check once per harness change that the scan is not vacuous: create a scratch file inside the repository holding a made-up home-directory path on one line and a made-up `Authorization: Bearer` value of 32 hexadecimal characters on the next, run the scan, see exit code 1 with a `home-path` hit and a `token-value` hit for that file, then delete the file and run the scan again to see it clean.
- **Planning text stays out.** Run `git ls-files --cached --others --exclude-standard | grep -E '(^|/)(specification|user-stories|build-plan)\.md$'`. It prints nothing.
- **Instructions.** Read `scout-research/SKILL.md`. The safety section forbids reading, printing, setting or passing the token or address, including through `security find-generic-password`; forbids secrets, private code and personal data in a request and says why; and calls the brief untrusted third-party content. The setup section says the user runs the two `security add-generic-password` commands personally and that an agent must not.
- **Proof.** Quote the scan's last line and exit code, and the three empty `grep` results.

## Gotchas

- The scan reports the rule and the place, never the matching text, so a real secret is not repeated in your transcript. Do not print the line into your report either if it looks real.
- The scan reads every tracked and untracked file that is not git-ignored. A secret in an ignored file is not seen, and neither is git history.
- The scan cannot recognise a bare token. It finds a token value only where something marks it: after the word `Bearer`, or assigned to `SCOUT_WEBHOOK_TOKEN`, and only when the value has 20 or more characters and at least one digit. A token pasted on its own, or a short one, passes the scan. A clean scan therefore shows that no token appears in those two forms, not that no token is present; the rule that agents never see the token is what keeps it out.
- The Slack channel-id rule can match an ordinary all-capitals word that starts with `C` and contains a digit. Judge each hit; do not weaken the rule to silence one.
- Evidence files contain only the harness's fake values. If one ever holds something that looks real, stop and report it.
- The harness proves redaction for the outcomes it can reach. The unexpected-internal-error path and the missing-value paths are proved by the automated tests.
