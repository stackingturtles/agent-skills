# Send a research request

An agent runs one command with a topic and, optionally, context and focus. The command sends one request to Scout's webhook, never more, and tells the agent what happened: a line of JSON with a 6-digit reference tag when the request was or may have been received, or one line of explanation and a distinct exit code when it was not.

## Sub-features

- `send-accepted` sends one POST and prints the tag, the status and the send time.
- `send-body` sends only `topic`, `context` and `focus`, and puts the tag instruction in `context`.
- `send-auth-rejected` reports a 401 or 403 with exit code 5.
- `send-other-status` reports any other status, including a redirect it does not follow, with exit code 6.
- `send-not-delivered` tries to connect twice, one second apart, then exits with code 7.
- `send-outcome-unknown` exits with code 8 and still prints the tag when no response arrives.
- `send-invalid-input` rejects an empty topic, and any option for a token or URL, with exit code 2.
- `send-not-configured` rejects an unusable URL with exit code 3 before sending.
- `send-profile` refuses any Claude Code profile except the default, with exit code 4.

## How to get to it (user POV)

- Run `python3 <skill-directory>/scripts/scout_request.py --topic <text> [--context <text>] [--focus <text>]`, as `scout-research/SKILL.md` shows.

## Driving it with run_with_stub.py

Preconditions:

- The baseline preconditions in `README.md` hold.
- Nothing else is needed: the harness supplies fake values, so no stored secret is read and nothing leaves the machine.

Below, `H` stands for `python3 skills/verify-agent-skills/scripts/run_with_stub.py`.

- **Accepted, with every field.** Run `H --journey send-accepted --status 202 --expect-exit 0 --expect-requests 1 -- --topic "What do Zürich developers say about agent memory?" --context "Verification run against a local stub" --focus "r/LocalLLaMA, past 30 days"`. Exit code 0 and empty `stderr`. `stdout` is one line of JSON with exactly `ref`, `status`, `sent_at`, `sent_at_epoch`: `ref` is six digits as text, `status` is `202`, `sent_at` looks like `2030-01-31T09:30:00Z` and is the same instant as the integer `sent_at_epoch`. The stub received one `POST` with content type `application/json`, the configured path and the configured bearer value.
- **Body.** In the same evidence, the request `body` has exactly the keys `topic`, `context` and `focus`. `topic` and `focus` equal what you passed, including the non-ASCII character. `context` is your context, a blank line, then `Start the first line of your Slack brief with [ref <tag>].` where `<tag>` equals `ref` in `stdout`.
- **Body without optional fields.** Run `H --journey send-topic-only --expect-exit 0 --expect-requests 1 -- --topic "t"`. The `body` has only `topic` and `context`, and `context` is the tag sentence alone.
- **Authentication rejected.** Run `H --journey send-auth-rejected --status 401 --expect-exit 5 --expect-requests 1 -- --topic "t"`, and again with `--status 403` and another journey name. Exit code 5, empty `stdout`, one line on `stderr` telling the agent to have the user check or rotate the token, exactly one request.
- **Other status.** Run `H --journey send-server-error --status 500 --expect-exit 6 --expect-requests 1 -- --topic "t"`. Exit code 6, empty `stdout`, one `stderr` line that includes `500`, exactly one request. For a 5xx the line also says Scout may still have accepted the request and not to send it again unless the user says so.
- **Redirect not followed.** Run `H --journey send-redirect --status 302 --redirect --expect-exit 6 --expect-requests 1 -- --topic "t"`. Exit code 6, `stderr` includes `302`, and `redirect_target_requests` is `0`.
- **Not delivered.** Run `H --journey send-not-delivered --not-listening --expect-exit 7 --expect-requests 0 -- --topic "t"`. Exit code 7, empty `stdout`, one `stderr` line saying nothing was delivered. `seconds` is a little over 1, which shows the single one-second wait between the two attempts.
- **Outcome unknown.** Run `H --journey send-outcome-unknown --no-response --expect-exit 8 --expect-requests 1 -- --topic "t"`. It takes about 10 seconds. Exit code 8. `stdout` is the same JSON line with `status` set to `null`. `stderr` is one line saying the outcome is unknown and the request must not be sent again. Exactly one request.
- **Invalid input.** Run `H --journey send-invalid-input --expect-exit 2 --expect-requests 0 -- --topic "   "`. Exit code 2, empty `stdout`, one `stderr` line, no request.
- **No option for secrets.** Run `H --journey send-secret-option --expect-exit 2 --expect-requests 0 -- --topic "t" --token verify-fake-token-not-a-secret`. Exit code 2, no request, and `leaked` is empty: the value you passed is not echoed.
- **Unusable URL.** Run `H --journey send-rejected-url --rejected-url --expect-exit 3 --expect-requests 0 -- --topic "t"`. Exit code 3, empty `stdout`, one `stderr` line naming `SCOUT_WEBHOOK_URL`, the Keychain service `scout-research` and the account `webhook-url`, without any value.
- **Other profile refused.** Run `H --journey send-wrong-profile --profile .claude-conquer --expect-exit 4 --expect-requests 0 -- --topic "t"`, and again with `--profile .claude-shapeshifters`. Exit code 4, empty `stdout`, one `stderr` line saying the skill is limited to the Stacking Turtles profile, no request.
- **Default profile allowed.** Run `H --journey send-default-profile --profile .claude --expect-exit 0 --expect-requests 1 -- --topic "t"`. Exit code 0 and one request.
- **Order of checks.** Run `H --journey send-order --profile .claude-conquer --expect-exit 2 --expect-requests 0 -- --topic ""`. Exit code 2, not 4: input is validated before the profile is checked.
- **Proof.** Keep the evidence files `build/verification/send-*.json`. In every one, `leaked` is `[]`, `response_body_printed` is `false` and `new_files` is `[]`.

## Gotchas

- Never drive this feature by running the sender directly with `--topic`. On a configured machine that sends a real request to Scout.
- The harness cannot show a missing token or URL: it always sets both, on purpose, so a stored secret is never read during a sending journey. The missing-value cases are covered by the automated tests, which replace the Keychain lookup.
- `send-outcome-unknown` really waits for the sender's 10-second response timeout. A much shorter or longer run is a finding.
- A tag is random. Compare the tag in `stdout` with the tag in the request body of the same run, not with a value from this file.
- The stub speaks plain HTTP on the loopback interface. These journeys do not prove a TLS connection; only the live journey does.
- An exit code of 1 in any journey is an unexpected internal error and always a finding.
