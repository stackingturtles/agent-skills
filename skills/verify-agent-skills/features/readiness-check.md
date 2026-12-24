# Readiness check

The user or an agent runs the sender with `--check` to learn whether a request could be sent, without spending a research run. It answers with yes/no values only and never contacts Scout.

## Sub-features

- `check-ready` reports all four answers as `true` and exits with code 0.
- `check-no-send` sends nothing in any state, even when a topic is also given.
- `check-profile` reports the profile refusal, leaves the other two answers `null`, and exits with code 4.
- `check-not-configured` reports the missing or unusable value and exits with code 3.
- `check-real-keychain` reports whether the user's stored values can be read on this machine.

## How to get to it (user POV)

- Run `python3 <skill-directory>/scripts/scout_request.py --check`, as `scout-research/SKILL.md` shows.

## Driving it with run_with_stub.py

Preconditions:

- The baseline preconditions in `README.md` hold.
- For `check-real-keychain` only: the user has stored both Keychain items, and the session is the Stacking Turtles profile (`CLAUDE_CONFIG_DIR` unset or pointing at the default directory).

Below, `H` stands for `python3 skills/verify-agent-skills/scripts/run_with_stub.py`.

- **Ready.** Run `H --journey check-ready --expect-exit 0 --expect-requests 0 -- --check`. Exit code 0, empty `stderr`. `stdout` is one line of JSON with exactly `ready`, `profile_ok`, `url_configured`, `token_configured`, all `true`. The stub received nothing.
- **With a topic.** Run `H --journey check-with-topic --expect-exit 0 --expect-requests 0 -- --check --topic "t"`. The same result, and still no request.
- **Other profile.** Run `H --journey check-wrong-profile --profile .claude-shapeshifters --expect-exit 4 --expect-requests 0 -- --check`. Exit code 4. `ready` and `profile_ok` are `false`; `url_configured` and `token_configured` are `null`. One `stderr` line names the profile.
- **Unusable URL.** Run `H --journey check-rejected-url --rejected-url --expect-exit 3 --expect-requests 0 -- --check`. Exit code 3. `ready` and `url_configured` are `false`; `profile_ok` and `token_configured` are `true`. One `stderr` line names the URL and prints no value.
- **Real Keychain.** Run `env -u SCOUT_WEBHOOK_URL -u SCOUT_WEBHOOK_TOKEN python3 scout-research/scripts/scout_request.py --check` with a time limit of about 20 seconds. On a configured machine: exit code 0 and all four answers `true`, within a second or two, with no macOS prompt. Report the output line, the exit code, and whether a prompt appeared or the command hung. This command sends nothing and prints no secret.
- **Proof.** Keep `build/verification/check-*.json`, and quote the real-Keychain output line and exit code in your report.

## Gotchas

- The real-Keychain command is the only recipe that touches stored secrets, and it prints yes/no only. Do not add `--topic` to it, and do not replace it with a `security` command of your own.
- If the real-Keychain command hangs, macOS is probably showing a Keychain access prompt to the user. Report that. Do not work around it.
- `url_configured: true` means the stored value has an acceptable form. It does not mean the address is correct or reachable; only the live journey shows that.
- A missing token cannot be shown through the harness, which always sets both values. The automated tests cover it.
- The exit code matters as much as the JSON: `ready: false` comes with 4 for the profile and 3 for configuration.
