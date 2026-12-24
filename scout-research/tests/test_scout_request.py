"""Behaviour of scripts/scout_request.py, exercised in-process against a loopback stub.

Fixtures live in conftest.py. No test opens a non-loopback connection or runs
the real macOS `security` tool; the two guard fixtures fail any test that tries.
"""

import ast
import inspect
import json
import re
import runpy
import socket
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import scout_request

TAG_INSTRUCTION = "Start the first line of your Slack brief with [ref {tag}]."
OTHER_PROFILES = ("~/.claude-conquer", "~/.claude-shapeshifters")

# What must never be committed under the skill. The search text is assembled so
# that this file does not match itself.
WEBHOOK_HOST = "cursor" + "." + "sh"
UUID_SHAPE = re.compile("-".join(f"[0-9a-f]{{{length}}}" for length in (8, 4, 4, 4, 12)))
CHANNEL_ID_SHAPE = re.compile(r"\bC(?=[A-Z0-9]*[0-9])[A-Z0-9]{8,11}\b")


def security_command(account: str) -> list[str]:
    return [
        "/usr/bin/security",
        "find-generic-password",
        "-s",
        "scout-research",
        "-a",
        account,
        "-w",
    ]


def assert_one_line(text: str) -> None:
    assert text.strip(), "expected one line, got nothing"
    assert text.endswith("\n")
    assert text.count("\n") == 1, f"expected exactly one line, got: {text!r}"


def files_under(*roots: Path) -> set[Path]:
    return {path for root in roots for path in root.rglob("*")}


# ============================================================== S-TESTS: scaffolding


def test_network_guard_fails_a_connection_to_a_non_loopback_address(network_guard: Any) -> None:
    with socket.socket() as sock, pytest.raises(pytest.fail.Exception, match="non-loopback"):
        sock.connect(("192.0.2.1", 9))
    assert network_guard.blocked == [("192.0.2.1", 9)]
    network_guard.blocked.clear()


def test_network_guard_fails_a_lookup_of_a_non_loopback_host(network_guard: Any) -> None:
    with pytest.raises(pytest.fail.Exception, match="non-loopback"):
        socket.create_connection(("example.invalid", 443), timeout=0.1)
    assert network_guard.blocked == ["example.invalid"]
    network_guard.blocked.clear()


def test_security_guard_fails_a_run_of_the_real_security_tool(security_guard: list[Any]) -> None:
    with pytest.raises(pytest.fail.Exception, match="/usr/bin/security"):
        subprocess.run(["/usr/bin/security", "help"], capture_output=True, check=False)
    assert len(security_guard) == 1
    security_guard.clear()


def test_script_cannot_reach_the_real_keychain_from_a_test(security_guard: list[Any]) -> None:
    # No environment values and no fake Keychain: the script's own lookup is stopped.
    with pytest.raises(pytest.fail.Exception, match="/usr/bin/security"):
        scout_request.main(["--check"])
    assert security_guard == [security_command("webhook-url")]
    security_guard.clear()


def test_entry_function_takes_an_argument_list_and_returns_an_int() -> None:
    assert list(inspect.signature(scout_request.main).parameters) == ["argv"]
    code = scout_request.main(["--topic", ""])
    assert type(code) is int
    assert code == 2


def test_running_the_file_as_a_program_exits_with_the_entry_function_code(
    script_path: Path, sandbox: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(sandbox.home / ".claude-conquer"))
    monkeypatch.setattr(sys, "argv", [str(script_path), "--check"])
    with pytest.raises(SystemExit) as raised:
        runpy.run_path(str(script_path), run_name="__main__")
    assert raised.value.code == 4


def test_script_imports_only_standard_library_modules(script_path: Path) -> None:
    imported: set[str] = set()
    for node in ast.walk(ast.parse(script_path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative imports are not standard-library imports"
            assert node.module is not None
            imported.add(node.module.split(".")[0])
    assert imported, "the script should import something"
    assert imported <= sys.stdlib_module_names, sorted(imported - sys.stdlib_module_names)


def test_help_describes_the_options_and_exits_zero(run: Callable[..., Any]) -> None:
    result = run("--help")
    assert result.code == 0
    for option in ("--topic", "--context", "--focus", "--check"):
        assert option in result.out
    assert result.err == ""


# ======================================================================= S-RESOLVE


def test_environment_token_is_used_and_only_the_url_is_read_from_the_keychain(
    stub: Any, keychain: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", "token-from-environment")
    keychain.items = {"webhook-url": stub.url, "webhook-token": "token-from-keychain"}

    result = run("--topic", "anything")

    assert result.code == 0
    assert stub.requests[0].headers["Authorization"] == "Bearer token-from-environment"
    assert keychain.accounts() == ["webhook-url"]


def test_environment_url_is_used_and_only_the_token_is_read_from_the_keychain(
    stub: Any,
    make_stub: Callable[..., Any],
    keychain: Any,
    run: Callable[..., Any],
    monkeypatch: Any,
) -> None:
    keychain_stub = make_stub()
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", stub.url)
    keychain.items = {"webhook-url": keychain_stub.url, "webhook-token": "token-from-keychain"}

    result = run("--topic", "anything")

    assert result.code == 0
    assert len(stub.requests) == 1
    assert keychain_stub.requests == []
    assert stub.requests[0].headers["Authorization"] == "Bearer token-from-keychain"
    assert keychain.accounts() == ["webhook-token"]


@pytest.mark.parametrize("environment", [None, ""], ids=["unset", "empty"])
def test_unset_or_empty_variables_are_read_with_the_exact_security_command(
    environment: str | None,
    stub: Any,
    keychain: Any,
    run: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if environment is not None:
        monkeypatch.setenv("SCOUT_WEBHOOK_URL", environment)
        monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", environment)
    keychain.items = {"webhook-url": stub.url, "webhook-token": "token-from-keychain"}

    result = run("--topic", "anything")

    assert result.code == 0
    assert keychain.calls == [security_command("webhook-url"), security_command("webhook-token")]
    # The fake returns each value followed by a newline, as the real tool does.
    request = stub.requests[0]
    assert request.path == stub.path
    assert request.headers["Authorization"] == "Bearer token-from-keychain"


def test_keychain_lookup_never_goes_through_a_shell(
    stub: Any, keychain: Any, run: Callable[..., Any]
) -> None:
    keychain.items = {"webhook-url": stub.url, "webhook-token": "token-from-keychain"}
    run("--check")
    assert keychain.options
    assert all(not options.get("shell", False) for options in keychain.options)


def test_missing_token_exits_3_names_where_to_store_it_and_sends_nothing(
    stub: Any, keychain: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", stub.url)

    result = run("--topic", "anything")

    assert result.code == 3
    assert result.out == ""
    assert_one_line(result.err)
    for name in ("SCOUT_WEBHOOK_TOKEN", "scout-research", "webhook-token"):
        assert name in result.err
    assert stub.requests == []


def test_missing_url_exits_3_names_where_to_store_it_and_sends_nothing(
    stub: Any,
    keychain: Any,
    run: Callable[..., Any],
    fake_token: str,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 3
    assert result.out == ""
    assert_one_line(result.err)
    for name in ("SCOUT_WEBHOOK_URL", "scout-research", "webhook-url"):
        assert name in result.err
    assert network_guard.connection_attempts == []
    assert stub.requests == []


def test_missing_security_tool_exits_3_with_one_line_and_no_traceback(
    tmp_path: Path, run: Callable[..., Any], network_guard: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scout_request, "SECURITY_BIN", str(tmp_path / "no-such-dir" / "security"))

    result = run("--topic", "anything")

    assert result.code == 3
    assert result.out == ""
    assert_one_line(result.err)
    assert "Traceback" not in result.err
    assert network_guard.connection_attempts == []


def test_keychain_lookup_that_times_out_counts_as_not_configured(
    run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def hang(command: list[str], **options: Any) -> None:
        raise subprocess.TimeoutExpired(command, options["timeout"])

    monkeypatch.setattr(scout_request.subprocess, "run", hang)

    result = run("--check")

    assert result.code == 3
    assert result.json() == {
        "ready": False,
        "profile_ok": True,
        "url_configured": False,
        "token_configured": False,
    }


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/fake-hook",
        "http://192.0.2.1/fake-hook",
        "ftp://127.0.0.1/fake-hook",
        "file:///fake-hook",
        "127.0.0.1:8080/fake-hook",
        "https://example.com:not-a-port/fake-hook",
        "https://example.com/fake hook",
    ],
)
def test_url_that_breaks_the_scheme_rule_exits_3_and_sends_nothing(
    url: str,
    run: Callable[..., Any],
    fake_token: str,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 3
    assert result.out == ""
    assert_one_line(result.err)
    assert "SCOUT_WEBHOOK_URL" in result.err
    assert network_guard.connection_attempts == []


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:9/fake-hook",
        "http://localhost:9/fake-hook",
        "http://[::1]:9/fake-hook",
        "https://example.invalid/fake-hook",
        "HTTPS://example.invalid:8443/fake-hook?key=value",
    ],
)
def test_https_and_loopback_http_urls_are_accepted(
    url: str, run: Callable[..., Any], fake_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--check")

    assert result.code == 0
    assert result.json()["url_configured"] is True


def test_request_is_delivered_to_a_localhost_url(
    stub: Any, run: Callable[..., Any], fake_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", f"http://localhost:{stub.port}{stub.path}?key=value")
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 0
    assert [request.path for request in stub.requests] == [f"{stub.path}?key=value"]


@pytest.mark.parametrize(
    ("url", "target"),
    [
        ("http://[::1]/fake-hook", ("::1", 80)),
        ("https://[::1]/fake-hook", ("::1", 443)),
        ("http://[::1]:8080/fake-hook", ("::1", 8080)),
        ("http://localhost/fake-hook", ("localhost", 80)),
        ("https://scout.invalid/fake-hook", ("scout.invalid", 443)),
    ],
)
def test_url_without_a_port_connects_to_the_scheme_default_port(
    url: str,
    target: tuple[str, int],
    run: Callable[..., Any],
    fake_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    targets: list[Any] = []

    def refuse(address: Any, *rest: Any, **options: Any) -> None:
        targets.append(address)
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 7
    assert targets == [target, target]


@pytest.mark.parametrize("url", ["http://127.0.0.1:0/fake-hook", "https://example.invalid:0/hook"])
def test_url_with_port_zero_exits_3_and_sends_nothing(
    url: str,
    run: Callable[..., Any],
    fake_token: str,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 3
    assert result.out == ""
    assert_one_line(result.err)
    assert network_guard.connection_attempts == []


@pytest.mark.parametrize("url", ["https://", "https:///fake-hook", "http://:8080/fake-hook"])
def test_url_without_a_host_exits_3_and_sends_nothing(
    url: str,
    run: Callable[..., Any],
    fake_token: str,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 3
    assert result.out == ""
    assert network_guard.connection_attempts == []


@pytest.mark.parametrize("token", ["two words", "line\nbreak", "tab\tinside", "caf\u00e9"])
def test_token_that_cannot_be_a_header_value_exits_3_and_sends_nothing(
    token: str, configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", token)

    result = run("--topic", "anything")

    assert result.code == 3
    assert_one_line(result.err)
    assert "SCOUT_WEBHOOK_TOKEN" in result.err
    assert token not in result.err
    assert configured.requests == []


# =========================================================================== S-TAG


def test_tag_is_six_decimal_digits_from_the_secrets_module(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    upper_bounds: list[int] = []

    def randbelow(upper_bound: int) -> int:
        upper_bounds.append(upper_bound)
        return 987654

    monkeypatch.setattr(scout_request.secrets, "randbelow", randbelow)

    result = run("--topic", "anything")

    assert upper_bounds == [1_000_000]
    assert result.json()["ref"] == "987654"


def test_tag_from_the_real_random_source_matches_the_six_digit_pattern(
    configured: Any, run: Callable[..., Any]
) -> None:
    for _ in range(5):
        assert re.fullmatch(r"^[0-9]{6}$", run("--topic", "anything").json()["ref"])


def test_tag_keeps_leading_zeros(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scout_request.secrets, "randbelow", lambda upper_bound: 42)
    assert run("--topic", "anything").json()["ref"] == "000042"


def test_tag_is_generated_once_per_run_and_shared_by_body_and_output(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    values = iter([1, 2, 3])
    monkeypatch.setattr(scout_request.secrets, "randbelow", lambda upper_bound: next(values))

    first = run("--topic", "anything")
    second = run("--topic", "anything")

    assert [first.json()["ref"], second.json()["ref"]] == ["000001", "000002"]
    assert next(values) == 3, "each run must draw exactly one random number"
    contexts = [request.json()["context"] for request in configured.requests]
    assert contexts == [TAG_INSTRUCTION.format(tag="000001"), TAG_INSTRUCTION.format(tag="000002")]


def test_topic_reaches_scout_unchanged_including_non_ascii(
    configured: Any, run: Callable[..., Any]
) -> None:
    topic = '  Zürich "café" 日本語 — ☕ tabs\tand\nnewlines  '

    assert run("--topic", topic).code == 0

    assert configured.requests[0].json()["topic"] == topic


def test_caller_context_is_followed_by_a_blank_line_and_the_tag_instruction(
    configured: Any, run: Callable[..., Any]
) -> None:
    result = run("--topic", "anything", "--context", "Background for Scout.")

    tag = result.json()["ref"]
    expected = "Background for Scout.\n\n" + TAG_INSTRUCTION.format(tag=tag)
    assert configured.requests[0].json()["context"] == expected


def test_context_is_only_the_tag_instruction_when_none_is_given(
    configured: Any, run: Callable[..., Any]
) -> None:
    result = run("--topic", "anything")

    tag = result.json()["ref"]
    assert configured.requests[0].json()["context"] == TAG_INSTRUCTION.format(tag=tag)


def test_focus_is_sent_unchanged_when_given(configured: Any, run: Callable[..., Any]) -> None:
    focus = "r/LocalLLaMA and X threads, past 30 days — ünïcode"
    run("--topic", "anything", "--focus", focus)
    assert configured.requests[0].json()["focus"] == focus


def test_focus_key_is_absent_when_not_given(configured: Any, run: Callable[..., Any]) -> None:
    run("--topic", "anything")
    assert "focus" not in configured.requests[0].json()


@pytest.mark.parametrize(
    ("extra", "expected_keys"),
    [
        ((), {"topic", "context"}),
        (("--context", "background"), {"topic", "context"}),
        (("--focus", "angles"), {"topic", "context", "focus"}),
        (("--context", "background", "--focus", "angles"), {"topic", "context", "focus"}),
    ],
)
def test_body_holds_only_the_documented_fields(
    extra: tuple[str, ...], expected_keys: set[str], configured: Any, run: Callable[..., Any]
) -> None:
    run("--topic", "anything", *extra)
    assert set(configured.requests[0].json()) == expected_keys


@pytest.mark.parametrize(
    "args", [(), ("--topic", ""), ("--topic", "   \t\n ")], ids=["missing", "empty", "whitespace"]
)
def test_unusable_topic_exits_2_before_profile_keychain_or_network(
    args: tuple[str, ...],
    stub: Any,
    keychain: Any,
    run: Callable[..., Any],
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A refused profile and an unconfigured Keychain would give 4 or 3 if reached.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/.claude-conquer")

    result = run(*args)

    assert result.code == 2
    assert result.out == ""
    assert_one_line(result.err)
    assert keychain.calls == []
    assert network_guard.connection_attempts == []
    assert stub.requests == []


# ========================================================================== S-SEND


def test_stub_receives_one_post_with_json_content_type_and_bearer_token(
    configured: Any, run: Callable[..., Any], fake_token: str
) -> None:
    assert run("--topic", "anything").code == 0

    assert len(configured.requests) == 1
    request = configured.requests[0]
    assert request.method == "POST"
    assert request.path == configured.path
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["Authorization"] == f"Bearer {fake_token}"


def test_default_response_timeout_is_ten_seconds(
    configured: Any, run: Callable[..., Any], network_guard: Any
) -> None:
    assert scout_request.RESPONSE_TIMEOUT_SECONDS == 10

    assert run("--topic", "anything").code == 0

    assert network_guard.connection_attempts == [(("127.0.0.1", configured.port), 10)]


@pytest.mark.parametrize("status", [200, 202, 204])
def test_accepted_status_exits_0_with_one_json_line_and_silent_stderr(
    status: int, configured: Any, run: Callable[..., Any]
) -> None:
    configured.status = status

    result = run("--topic", "anything")

    assert result.code == 0
    assert result.err == ""
    assert_one_line(result.out)
    assert list(result.json()) == ["ref", "status", "sent_at", "sent_at_epoch"]
    assert result.json()["status"] == status
    assert len(configured.requests) == 1


def test_accepted_output_has_the_documented_types_and_one_instant(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scout_request, "_clock", lambda: 1_700_000_000.0)

    output = run("--topic", "anything").json()

    assert type(output["ref"]) is str
    assert re.fullmatch(r"[0-9]{6}", output["ref"])
    assert type(output["status"]) is int
    assert type(output["sent_at_epoch"]) is int
    assert output["sent_at_epoch"] == 1_700_000_000
    assert output["sent_at"] == "2023-11-14T22:13:20Z"


def test_send_time_from_the_real_clock_is_utc_in_the_documented_form(
    configured: Any, run: Callable[..., Any]
) -> None:
    output = run("--topic", "anything").json()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", output["sent_at"])


def test_send_time_is_the_clock_value_read_before_sending_despite_a_slow_response(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = {"now": 1_700_000_000.9}

    def request_arrived() -> None:
        clock["now"] += 3600

    monkeypatch.setattr(scout_request, "_clock", lambda: clock["now"])
    configured.on_request = request_arrived
    configured.delay_seconds = 0.2

    output = run("--topic", "anything").json()

    assert clock["now"] > 1_700_003_600, "the stub should have moved the clock on"
    assert output["sent_at_epoch"] == 1_700_000_000
    assert output["sent_at"] == "2023-11-14T22:13:20Z"


@pytest.mark.parametrize("status", [401, 403])
def test_authentication_rejection_exits_5_after_exactly_one_request(
    status: int, configured: Any, run: Callable[..., Any], sandbox: Any
) -> None:
    configured.status = status

    result = run("--topic", "anything")

    assert result.code == 5
    assert result.out == ""
    assert_one_line(result.err)
    assert len(configured.requests) == 1
    assert sandbox.waits == []


@pytest.mark.parametrize("status", [301, 302, 400, 404, 429, 500])
def test_other_status_exits_6_names_the_status_after_exactly_one_request(
    status: int, configured: Any, run: Callable[..., Any], sandbox: Any
) -> None:
    configured.status = status

    result = run("--topic", "anything")

    assert result.code == 6
    assert result.out == ""
    assert_one_line(result.err)
    assert str(status) in result.err
    assert len(configured.requests) == 1
    assert sandbox.waits == []


@pytest.mark.parametrize(
    ("status", "may_have_been_accepted"),
    [(status, status >= 500) for status in (301, 302, 400, 404, 429, 500, 502, 503, 504)],
)
def test_only_a_server_error_warns_that_scout_may_have_accepted_the_request(
    status: int, may_have_been_accepted: bool, configured: Any, run: Callable[..., Any]
) -> None:
    configured.status = status

    result = run("--topic", "anything")

    assert result.code == 6
    assert result.out == ""
    assert_one_line(result.err)
    assert ("may still have accepted" in result.err) is may_have_been_accepted
    assert ("do not send it again unless the user says so" in result.err) is may_have_been_accepted
    assert ("did not accept" in result.err) is not may_have_been_accepted
    assert len(configured.requests) == 1


@pytest.mark.parametrize("status", [301, 302])
def test_redirect_is_not_followed(
    status: int, configured: Any, make_stub: Callable[..., Any], run: Callable[..., Any]
) -> None:
    target = make_stub()
    configured.status = status
    configured.extra_headers = {"Location": target.url}

    result = run("--topic", "anything")

    assert result.code == 6
    assert len(configured.requests) == 1
    assert target.requests == []


def test_nothing_listening_means_two_attempts_one_wait_and_exit_7(
    closed_port: int,
    run: Callable[..., Any],
    sandbox: Any,
    network_guard: Any,
    fake_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", f"http://127.0.0.1:{closed_port}/fake-hook")
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 7
    assert result.out == ""
    assert_one_line(result.err)
    assert len(network_guard.connection_attempts) == 2
    assert sandbox.waits == [1]


def test_refused_first_attempt_then_success_sends_exactly_one_request(
    closed_port: int,
    make_stub: Callable[..., Any],
    run: Callable[..., Any],
    network_guard: Any,
    fake_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []
    late_stubs: list[Any] = []

    def wait_then_start_listening(seconds: float) -> None:
        waits.append(seconds)
        late_stubs.append(make_stub(closed_port))

    monkeypatch.setattr(scout_request, "_sleep", wait_then_start_listening)
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", f"http://127.0.0.1:{closed_port}/fake-hook")
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 0
    assert result.json()["status"] == 200
    assert waits == [1]
    assert len(network_guard.connection_attempts) == 2
    assert len(late_stubs[0].requests) == 1


def test_unresolved_name_is_not_delivered(
    run: Callable[..., Any], sandbox: Any, fake_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    lookups: list[Any] = []

    def cannot_resolve(host: Any, *rest: Any, **options: Any) -> None:
        lookups.append(host)
        raise socket.gaierror(socket.EAI_NONAME, "name not known")

    monkeypatch.setattr(socket, "getaddrinfo", cannot_resolve)
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", "https://scout.invalid/fake-hook")
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--topic", "anything")

    assert result.code == 7
    assert result.out == ""
    assert lookups == ["scout.invalid", "scout.invalid"]
    assert sandbox.waits == [1]


def test_timeout_before_connecting_is_not_delivered(
    configured: Any, run: Callable[..., Any], sandbox: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[Any] = []

    def never_connects(address: Any, *rest: Any, **options: Any) -> None:
        attempts.append(address)
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket, "create_connection", never_connects)

    result = run("--topic", "anything")

    assert result.code == 7
    assert result.out == ""
    assert len(attempts) == 2
    assert sandbox.waits == [1]
    assert configured.requests == []


def test_no_response_after_sending_is_outcome_unknown_and_never_retried(
    configured: Any,
    run: Callable[..., Any],
    sandbox: Any,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured.respond = False
    monkeypatch.setattr(scout_request, "RESPONSE_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr(scout_request, "_clock", lambda: 1_700_000_000.0)

    result = run("--topic", "anything")

    assert result.code == 8
    assert configured.received.wait(timeout=5)
    assert len(configured.requests) == 1
    assert len(network_guard.connection_attempts) == 1
    assert sandbox.waits == []
    assert_one_line(result.out)
    output = result.json()
    assert list(output) == ["ref", "status", "sent_at", "sent_at_epoch"]
    assert output["status"] is None
    assert output["sent_at_epoch"] == 1_700_000_000
    assert output["sent_at"] == "2023-11-14T22:13:20Z"
    assert output["ref"] in configured.requests[0].json()["context"]
    assert_one_line(result.err)
    assert "unknown" in result.err.lower()
    assert "do not send" in result.err.lower()


def test_connection_closed_without_a_response_is_outcome_unknown_and_never_retried(
    configured: Any, run: Callable[..., Any], sandbox: Any, network_guard: Any
) -> None:
    configured.drop = True

    result = run("--topic", "anything")

    assert result.code == 8
    assert result.json()["status"] is None
    assert len(configured.requests) == 1
    assert len(network_guard.connection_attempts) == 1
    assert sandbox.waits == []


@pytest.mark.parametrize("status", [200, 302, 401, 500])
def test_response_body_is_never_printed(
    status: int, configured: Any, run: Callable[..., Any]
) -> None:
    configured.status = status

    result = run("--topic", "anything")

    assert len(configured.requests) == 1
    assert configured.body_marker not in result.combined


# ======================================================================= S-PROFILE


def test_unset_profile_variable_proceeds(configured: Any, run: Callable[..., Any]) -> None:
    assert run("--topic", "anything").code == 0
    assert len(configured.requests) == 1


def test_empty_profile_variable_proceeds_as_if_unset(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "")
    assert run("--topic", "anything").code == 0
    assert len(configured.requests) == 1


@pytest.mark.parametrize("form", ["tilde", "absolute", "symlink", "trailing-slash"])
def test_profile_variable_that_resolves_to_the_default_directory_proceeds(
    form: str, configured: Any, run: Callable[..., Any], sandbox: Any, monkeypatch: Any
) -> None:
    default = sandbox.home / ".claude"
    default.mkdir()
    link = sandbox.home / "linked-profile"
    link.symlink_to(default, target_is_directory=True)
    value = {
        "tilde": "~/.claude",
        "absolute": str(default),
        "symlink": str(link),
        "trailing-slash": f"{default}/",
    }[form]
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", value)

    assert run("--topic", "anything").code == 0
    assert len(configured.requests) == 1


@pytest.mark.parametrize("profile", OTHER_PROFILES)
@pytest.mark.parametrize("form", ["tilde", "absolute"])
def test_other_profile_exits_4_before_any_keychain_lookup_or_request(
    profile: str,
    form: str,
    stub: Any,
    keychain: Any,
    run: Callable[..., Any],
    sandbox: Any,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keychain.items = {"webhook-url": stub.url, "webhook-token": "token-from-keychain"}
    (sandbox.home / ".claude").mkdir()
    other = sandbox.home / profile.removeprefix("~/")
    other.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", profile if form == "tilde" else str(other))

    result = run("--topic", "anything")

    assert result.code == 4
    assert result.out == ""
    assert_one_line(result.err)
    assert "limited to the Stacking Turtles profile" in result.err
    assert keychain.calls == []
    assert network_guard.connection_attempts == []
    assert stub.requests == []


def test_input_validation_runs_before_the_profile_check(
    keychain: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/.claude-conquer")
    assert run("--topic", "").code == 2


def test_profile_check_runs_before_secret_resolution(
    keychain: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing is configured, so reaching secret resolution would give 3.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/.claude-shapeshifters")

    result = run("--topic", "anything")

    assert result.code == 4
    assert keychain.calls == []


# ========================================================================= S-CHECK

CHECK_KEYS = ["ready", "profile_ok", "url_configured", "token_configured"]


def test_check_reports_ready_without_a_topic_and_sends_nothing(
    configured: Any, run: Callable[..., Any], network_guard: Any
) -> None:
    result = run("--check")

    assert result.code == 0
    assert result.err == ""
    assert_one_line(result.out)
    assert list(result.json()) == CHECK_KEYS
    assert result.json() == dict.fromkeys(CHECK_KEYS, True)
    assert network_guard.connection_attempts == []
    assert configured.requests == []


def test_check_reads_the_keychain_when_the_environment_is_empty(
    stub: Any, keychain: Any, run: Callable[..., Any]
) -> None:
    keychain.items = {"webhook-url": stub.url, "webhook-token": "token-from-keychain"}

    result = run("--check")

    assert result.code == 0
    assert result.json() == dict.fromkeys(CHECK_KEYS, True)
    assert keychain.accounts() == ["webhook-url", "webhook-token"]
    assert stub.requests == []


@pytest.mark.parametrize("profile", OTHER_PROFILES)
def test_check_in_another_profile_reports_refusal_without_a_keychain_lookup(
    profile: str,
    configured: Any,
    keychain: Any,
    run: Callable[..., Any],
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", profile)

    result = run("--check")

    assert result.code == 4
    assert_one_line(result.out)
    assert list(result.json()) == CHECK_KEYS
    assert result.json() == {
        "ready": False,
        "profile_ok": False,
        "url_configured": None,
        "token_configured": None,
    }
    assert_one_line(result.err)
    assert "profile" in result.err
    assert keychain.calls == []
    assert network_guard.connection_attempts == []
    assert configured.requests == []


def test_check_with_a_missing_token_exits_3(
    stub: Any, keychain: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", stub.url)

    result = run("--check")

    assert result.code == 3
    assert_one_line(result.out)
    assert result.json() == {
        "ready": False,
        "profile_ok": True,
        "url_configured": True,
        "token_configured": False,
    }
    assert_one_line(result.err)
    assert "token" in result.err
    assert "SCOUT_WEBHOOK_TOKEN" in result.err
    assert "SCOUT_WEBHOOK_URL" not in result.err
    assert stub.requests == []


@pytest.mark.parametrize("url", [None, "http://example.com/fake-hook"], ids=["missing", "scheme"])
def test_check_with_a_missing_or_rejected_url_exits_3(
    url: str | None,
    keychain: Any,
    run: Callable[..., Any],
    fake_token: str,
    network_guard: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if url is not None:
        monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", fake_token)

    result = run("--check")

    assert result.code == 3
    assert_one_line(result.out)
    assert result.json() == {
        "ready": False,
        "profile_ok": True,
        "url_configured": False,
        "token_configured": True,
    }
    assert_one_line(result.err)
    assert "URL" in result.err
    assert "SCOUT_WEBHOOK_TOKEN" not in result.err
    assert network_guard.connection_attempts == []


def test_check_names_every_failing_item_on_one_line_without_values(
    keychain: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", "http://example.com/fake-hook/secret-path")
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", "malformed token value")

    result = run("--check")

    assert result.code == 3
    assert result.json()["url_configured"] is False
    assert result.json()["token_configured"] is False
    assert_one_line(result.err)
    assert "URL" in result.err
    assert "token" in result.err
    for value in ("example.com", "secret-path", "malformed token value"):
        assert value not in result.combined


def test_check_given_with_a_topic_still_sends_nothing(
    configured: Any, run: Callable[..., Any], network_guard: Any
) -> None:
    result = run("--check", "--topic", "a real question", "--context", "c", "--focus", "f")

    assert result.code == 0
    assert list(result.json()) == CHECK_KEYS
    assert network_guard.connection_attempts == []
    assert configured.requests == []


# ======================================================================== S-REDACT


class Scenario(NamedTuple):
    """One outcome of the script: its name, expected exit code and arguments."""

    name: str
    code: int
    args: tuple[str, ...]


SCENARIOS = [
    Scenario("accepted", 0, ("--topic", "t", "--context", "c", "--focus", "f")),
    Scenario("internal-error", 1, ("--topic", "t")),
    Scenario("invalid-input", 2, ("--topic", "  ")),
    Scenario("unknown-option", 2, ("--topic", "t")),  # --token and --url are appended
    Scenario("url-rejected", 3, ("--topic", "t")),
    Scenario("token-malformed", 3, ("--topic", "t")),
    Scenario("wrong-profile", 4, ("--topic", "t")),
    Scenario("auth-rejected", 5, ("--topic", "t")),
    Scenario("other-status", 6, ("--topic", "t")),
    Scenario("not-delivered", 7, ("--topic", "t")),
    Scenario("outcome-unknown", 8, ("--topic", "t")),
    Scenario("check-ready", 0, ("--check",)),
    Scenario("check-not-configured", 3, ("--check",)),
    Scenario("check-wrong-profile", 4, ("--check",)),
]


@pytest.fixture(params=SCENARIOS, ids=lambda scenario: scenario.name)
def outcome(
    request: pytest.FixtureRequest,
    stub: Any,
    closed_port: int,
    fake_token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Scenario, tuple[str, ...], str, str]:
    """Arrange one scenario; return it with its arguments, the URL and the token in use."""
    scenario: Scenario = request.param
    name, args = scenario.name, scenario.args
    url, token = stub.url, fake_token
    if name == "internal-error":

        def explode() -> str:
            raise RuntimeError(f"cannot reach {url} with {token}")

        monkeypatch.setattr(scout_request, "_new_tag", explode)
    elif name == "unknown-option":
        args = (*args, "--token", token, "--url", url)
    elif name in ("url-rejected", "check-not-configured"):
        url = f"http://example.com{stub.path}"
    elif name == "token-malformed":
        token = "fake token with spaces"
    elif name in ("wrong-profile", "check-wrong-profile"):
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/.claude-conquer")
    elif name == "auth-rejected":
        stub.status = 401
    elif name == "other-status":
        stub.status = 500
    elif name == "not-delivered":
        url = f"http://127.0.0.1:{closed_port}{stub.path}"
    elif name == "outcome-unknown":
        stub.respond = False
        monkeypatch.setattr(scout_request, "RESPONSE_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", token)
    return scenario, args, url, token


def test_no_outcome_prints_the_token_the_url_or_the_url_path(
    outcome: tuple[Scenario, tuple[str, ...], str, str], stub: Any, run: Callable[..., Any]
) -> None:
    scenario, args, url, token = outcome

    result = run(*args)

    assert result.code == scenario.code
    assert token not in result.combined
    assert url not in result.combined
    assert stub.path not in result.combined


def test_no_outcome_leaves_a_file_in_the_working_directory_or_home(
    outcome: tuple[Scenario, tuple[str, ...], str, str], sandbox: Any, run: Callable[..., Any]
) -> None:
    scenario, args, _, _ = outcome
    (sandbox.home / "existing.txt").write_text("kept", encoding="utf-8")
    before = files_under(sandbox.home, sandbox.cwd)

    result = run(*args)

    assert result.code == scenario.code
    assert files_under(sandbox.home, sandbox.cwd) == before


@pytest.mark.parametrize("option", ["--token", "--url"])
def test_there_is_no_option_that_accepts_a_token_or_url(
    option: str, configured: Any, run: Callable[..., Any]
) -> None:
    result = run("--topic", "anything", option, "value-that-must-not-be-echoed")

    assert result.code == 2
    assert result.out == ""
    assert_one_line(result.err)
    assert "value-that-must-not-be-echoed" not in result.err
    assert configured.requests == []


def test_abbreviated_options_are_rejected(configured: Any, run: Callable[..., Any]) -> None:
    assert run("--top", "anything").code == 2
    assert configured.requests == []


def test_security_tool_receives_only_the_service_and_account_names(
    stub: Any, keychain: Any, run: Callable[..., Any]
) -> None:
    keychain.items = {"webhook-url": stub.url, "webhook-token": "token-from-keychain"}

    assert run("--topic", "anything").code == 0

    assert keychain.calls == [security_command("webhook-url"), security_command("webhook-token")]
    passed = [argument for command in keychain.calls for argument in command]
    for secret in (stub.url, stub.path, "token-from-keychain"):
        assert all(secret not in argument for argument in passed)
    # Nothing secret reaches the child through its input or environment either.
    for options in keychain.options:
        assert options.get("input") is None
        assert options.get("env") is None


def test_unexpected_error_exits_1_naming_only_the_error_type(
    configured: Any, run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode() -> str:
        raise ZeroDivisionError("message text that must stay hidden")

    monkeypatch.setattr(scout_request, "_new_tag", explode)

    result = run("--topic", "anything")

    assert result.code == 1
    assert result.out == ""
    assert_one_line(result.err)
    assert "ZeroDivisionError" in result.err
    assert "message text that must stay hidden" not in result.err
    assert "Traceback" not in result.err
    assert configured.requests == []


def test_unexpected_error_message_holding_the_url_and_token_is_not_printed(
    configured: Any, run: Callable[..., Any], fake_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*args: Any, **options: Any) -> None:
        raise ValueError(f"bad request to {configured.url} using Bearer {fake_token}")

    monkeypatch.setattr(scout_request.http.client.HTTPConnection, "request", explode)

    result = run("--topic", "anything")

    assert result.code == 1
    assert_one_line(result.err)
    assert "ValueError" in result.err
    assert configured.url not in result.combined
    assert configured.path not in result.combined
    assert fake_token not in result.combined
    assert configured.requests == []


def test_no_file_in_the_skill_holds_a_webhook_address_routine_id_or_channel_id(
    skill_dir: Path,
) -> None:
    files = sorted(
        path for path in skill_dir.rglob("*") if path.is_file() and "__pycache__" not in path.parts
    )
    names = {path.relative_to(skill_dir).as_posix() for path in files}
    assert {"SKILL.md", "scripts/scout_request.py", "tests/test_scout_request.py"} <= names

    for path in files:
        text = path.read_text(encoding="utf-8")
        assert WEBHOOK_HOST not in text, path
        assert not UUID_SHAPE.search(text), path
        assert not CHANNEL_ID_SHAPE.search(text), path


def test_sensitive_literal_patterns_match_what_they_are_meant_to_catch() -> None:
    made_up_uuid = "-".join(["0" * 8, "1" * 4, "2" * 4, "3" * 4, "4" * 12])
    made_up_channel = "C" + "0" * 2 + "ABCDEFG"
    assert UUID_SHAPE.search(f"/hook/{made_up_uuid}")
    assert CHANNEL_ID_SHAPE.search(f"channel {made_up_channel} here")
    assert not CHANNEL_ID_SHAPE.search("CLAUDE_CONFIG_DIR and CHECKLIST")


def test_printed_json_is_plain_ascii(configured: Any, run: Callable[..., Any]) -> None:
    result = run("--topic", "Zürich ☕")
    assert result.out.isascii()
    assert json.loads(result.out)["status"] == 200
