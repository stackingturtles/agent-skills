#!/usr/bin/env python3
"""Send one research request to Scout and report what happened.

Usage:
    scout_request.py --topic TEXT [--context TEXT] [--focus TEXT]
    scout_request.py --check

Only this script reads the webhook address and token: from the environment
variables SCOUT_WEBHOOK_URL and SCOUT_WEBHOOK_TOKEN or, for a variable that is
unset or empty, from the macOS Keychain. Neither value is ever printed, logged,
written to disk or passed as a process argument.

Every accepted request starts a full research run, so the request is sent at
most once. The only retry is a second attempt to open the connection, made when
the first attempt failed and nothing can have been sent.

Standard library only. `subprocess` is used once, to run /usr/bin/security with
a fixed argument list and no shell; that import and that call carry bandit
`nosec` markers (B404, B603) for this reason.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets

# B404: subprocess is needed for one fixed command, /usr/bin/security (see _read_keychain).
import subprocess  # nosec B404
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import NoReturn
from urllib.parse import urlsplit

EXIT_OK = 0
EXIT_INTERNAL_ERROR = 1
EXIT_INVALID_INPUT = 2
EXIT_NOT_CONFIGURED = 3
EXIT_WRONG_PROFILE = 4
EXIT_AUTH_REJECTED = 5
EXIT_UNEXPECTED_STATUS = 6
EXIT_NOT_DELIVERED = 7
EXIT_OUTCOME_UNKNOWN = 8

PROFILE_VARIABLE = "CLAUDE_CONFIG_DIR"
DEFAULT_PROFILE_DIR = "~/.claude"

SECURITY_BIN = "/usr/bin/security"
KEYCHAIN_SERVICE = "scout-research"
KEYCHAIN_TIMEOUT_SECONDS = 30.0

RESPONSE_TIMEOUT_SECONDS = 10.0
CONNECT_ATTEMPTS = 2
RETRY_WAIT_SECONDS = 1.0
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
USER_AGENT = "scout-research-skill/1"

TAG_INSTRUCTION = "Start the first line of your Slack brief with [ref {tag}]."

USAGE_MESSAGE = (
    "Invalid arguments: use --topic TEXT with optional --context TEXT and --focus TEXT, or --check."
)
TOPIC_MESSAGE = "Invalid input: --topic is required and must not be empty."
PROFILE_MESSAGE = (
    "Refused: this skill is limited to the Stacking Turtles profile, "
    f"and {PROFILE_VARIABLE} points to a different profile."
)
UNKNOWN_MESSAGE = (
    "Outcome unknown: the request was sent but no response arrived, so Scout may already be "
    "researching; do not send it again, look for the brief with the reference tag."
)

# Replaced in tests so that no test waits or depends on the real time.
_clock = time.time
_sleep = time.sleep


class _UsageError(Exception):
    """Raised in place of argparse's own exit, whose message can echo argument values."""


class _ConfigError(Exception):
    """A value is missing or malformed. The message is fixed text and holds no value."""


class _NotDeliveredError(Exception):
    """No connection could be opened, so nothing was sent. Holds the error type name."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise _UsageError


@dataclass(frozen=True)
class _Setting:
    """One stored value: its name in messages and the two places it can be kept."""

    label: str
    variable: str
    account: str

    def problem(self, kind: str, advice: str) -> _ConfigError:
        return _ConfigError(
            f"Webhook {self.label} is {kind}: {self.variable} (or macOS Keychain service "
            f"{KEYCHAIN_SERVICE}, account {self.account}) {advice}."
        )


URL = _Setting("URL", "SCOUT_WEBHOOK_URL", "webhook-url")
TOKEN = _Setting("token", "SCOUT_WEBHOOK_TOKEN", "webhook-token")


@dataclass(frozen=True)
class _Endpoint:
    secure: bool
    host: str
    port: int | None
    target: str


def _fail(code: int, message: str) -> int:
    """Print one line on standard error and return the exit code."""
    print(message, file=sys.stderr)
    return code


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(
        prog="scout_request.py",
        description="Send one research request to Scout, or check that one could be sent.",
        allow_abbrev=False,
    )
    parser.add_argument("--topic", help="the research question (required unless --check)")
    parser.add_argument("--context", help="background, audience or why you are asking")
    parser.add_argument("--focus", help="angles, accounts, subreddits or timeframe to prioritise")
    parser.add_argument(
        "--check",
        action="store_true",
        help="report whether a request could be sent; sends nothing to Scout",
    )
    return parser.parse_args(argv)


def _profile_allowed() -> bool:
    """True unless CLAUDE_CONFIG_DIR names a directory other than the default profile."""
    configured = os.environ.get(PROFILE_VARIABLE, "")
    if not configured:
        return True
    return _resolved(configured) == _resolved(DEFAULT_PROFILE_DIR)


def _resolved(path: str) -> str:
    return os.path.realpath(os.path.expanduser(path))


def _read_keychain(account: str) -> str:
    """Return the stored value, or "" when the Keychain cannot supply one."""
    command = [SECURITY_BIN, "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"]
    try:
        # B603: absolute program path, fixed argument list of constants, no shell.
        completed = subprocess.run(  # nosec B603
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=KEYCHAIN_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout.removesuffix("\n")


def _lookup(setting: _Setting) -> str:
    """Return the value from the environment, else the Keychain; fail when both are empty."""
    value = os.environ.get(setting.variable, "") or _read_keychain(setting.account)
    if not value:
        raise setting.problem("not configured", "must be stored by the user, as SKILL.md describes")
    return value


def _is_header_safe(value: str) -> bool:
    """True for printable ASCII without spaces, which is safe in a request line or header."""
    return value.isascii() and value.isprintable() and " " not in value


def _parse_endpoint(url: str) -> _Endpoint | None:
    """Return where to send, or None when the address breaks the scheme or host rule."""
    if not _is_header_safe(url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    secure = parts.scheme == "https"
    if not host or not (secure or (parts.scheme == "http" and host in LOOPBACK_HOSTS)):
        return None
    if port == 0:
        return None
    target = parts.path or "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    return _Endpoint(secure=secure, host=host, port=port, target=target)


def _resolve_endpoint() -> _Endpoint:
    endpoint = _parse_endpoint(_lookup(URL))
    if endpoint is None:
        raise URL.problem("malformed", "must be an https:// address with a host")
    return endpoint


def _resolve_token() -> str:
    token = _lookup(TOKEN)
    if not _is_header_safe(token):
        raise TOKEN.problem("malformed", "must be printable text without spaces")
    return token


def _load_config() -> tuple[_Endpoint | None, str | None, list[str]]:
    """Resolve the address and the token independently; collect a message for each failure."""
    problems: list[str] = []
    endpoint: _Endpoint | None = None
    token: str | None = None
    try:
        endpoint = _resolve_endpoint()
    except _ConfigError as error:
        problems.append(str(error))
    try:
        token = _resolve_token()
    except _ConfigError as error:
        problems.append(str(error))
    return endpoint, token, problems


def _new_tag() -> str:
    """Six random decimal digits, leading zeros kept."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _build_body(topic: str, context: str | None, focus: str | None, tag: str) -> bytes:
    """Encode the request, asking Scout inside `context` to quote the reference tag."""
    instruction = TAG_INSTRUCTION.format(tag=tag)
    fields = {"topic": topic, "context": f"{context}\n\n{instruction}" if context else instruction}
    if focus:
        fields["focus"] = focus
    return json.dumps(fields).encode("ascii")


def _connect(endpoint: _Endpoint) -> http.client.HTTPConnection:
    """Open the connection, trying twice. Nothing has been sent while this fails."""
    connection_type = http.client.HTTPSConnection if endpoint.secure else http.client.HTTPConnection
    # The port is always passed: given only a host, http.client looks for a port after the
    # last colon, which splits an IPv6 address such as ::1.
    port = endpoint.port or connection_type.default_port
    error_name = ""
    for attempt in range(CONNECT_ATTEMPTS):
        if attempt:
            _sleep(RETRY_WAIT_SECONDS)
        connection = connection_type(endpoint.host, port, timeout=RESPONSE_TIMEOUT_SECONDS)
        try:
            connection.connect()
        except OSError as error:
            connection.close()
            error_name = type(error).__name__
        else:
            return connection
    raise _NotDeliveredError(error_name)


def _post(
    connection: http.client.HTTPConnection, target: str, token: str, body: bytes
) -> int | None:
    """Send the request once and return the HTTP status, or None when no response arrived.

    Redirects are not followed and the response body is not read.
    """
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
        "User-Agent": USER_AGENT,
    }
    try:
        connection.request("POST", target, body=body, headers=headers)
        return connection.getresponse().status
    except (OSError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def _report(tag: str, status: int | None, sent_at_epoch: int) -> int:
    """Print the outcome of a request that was sent and return its exit code."""
    if status in (401, 403):
        return _fail(
            EXIT_AUTH_REJECTED,
            f"Authentication rejected (HTTP {status}): ask the user to check or rotate "
            "the webhook token.",
        )
    if status is not None and status >= 500:
        # A gateway can answer with an error after Scout has already taken the request.
        return _fail(
            EXIT_UNEXPECTED_STATUS,
            f"Server error (HTTP {status}): Scout may still have accepted the request; "
            "do not send it again unless the user says so.",
        )
    if status is not None and not 200 <= status < 300:
        return _fail(
            EXIT_UNEXPECTED_STATUS,
            f"Scout did not accept the request (HTTP {status}); it was not sent again.",
        )
    sent_at = datetime.fromtimestamp(sent_at_epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    receipt = {"ref": tag, "status": status, "sent_at": sent_at, "sent_at_epoch": sent_at_epoch}
    print(json.dumps(receipt))
    if status is None:
        return _fail(EXIT_OUTCOME_UNKNOWN, UNKNOWN_MESSAGE)
    return EXIT_OK


def _send(topic: str, context: str | None, focus: str | None) -> int:
    if not _profile_allowed():
        return _fail(EXIT_WRONG_PROFILE, PROFILE_MESSAGE)
    endpoint, token, problems = _load_config()
    if endpoint is None or token is None:
        return _fail(EXIT_NOT_CONFIGURED, " ".join(problems))
    tag = _new_tag()
    body = _build_body(topic, context, focus, tag)
    sent_at_epoch = int(_clock())
    try:
        connection = _connect(endpoint)
    except _NotDeliveredError as error:
        return _fail(
            EXIT_NOT_DELIVERED,
            f"Not delivered: could not connect to the Scout webhook in {CONNECT_ATTEMPTS} "
            f"attempts ({error}); nothing was sent, so trying again later is safe.",
        )
    status = _post(connection, endpoint.target, token, body)
    return _report(tag, status, sent_at_epoch)


def _print_readiness(profile_ok: bool, url_ok: bool | None, token_ok: bool | None) -> None:
    """Print the readiness answers as one line of JSON; None means "not looked at"."""
    answers = {
        "ready": profile_ok and bool(url_ok) and bool(token_ok),
        "profile_ok": profile_ok,
        "url_configured": url_ok,
        "token_configured": token_ok,
    }
    print(json.dumps(answers))


def _check() -> int:
    """Report readiness as yes/no answers. Sends nothing."""
    if not _profile_allowed():
        _print_readiness(False, None, None)
        return _fail(EXIT_WRONG_PROFILE, PROFILE_MESSAGE)
    endpoint, token, problems = _load_config()
    _print_readiness(True, endpoint is not None, token is not None)
    if problems:
        return _fail(EXIT_NOT_CONFIGURED, " ".join(problems))
    return EXIT_OK


def _run(argv: list[str] | None) -> int:
    try:
        args = _parse_args(argv)
    except _UsageError:
        return _fail(EXIT_INVALID_INPUT, USAGE_MESSAGE)
    except SystemExit:
        return EXIT_OK  # argparse printed --help
    if args.check:
        return _check()
    if not (args.topic or "").strip():
        return _fail(EXIT_INVALID_INPUT, TOPIC_MESSAGE)
    return _send(args.topic, args.context, args.focus)


def main(argv: list[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    try:
        return _run(argv)
    except Exception as error:
        # Only the type is shown: a message or traceback could contain the URL or the token.
        return _fail(EXIT_INTERNAL_ERROR, f"Unexpected internal error: {type(error).__name__}.")


if __name__ == "__main__":
    sys.exit(main())
