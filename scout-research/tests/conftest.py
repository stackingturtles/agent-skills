"""Shared fixtures for the scout-research tests.

Every test runs offline and in-process:

* `network_guard` fails a test that opens a connection to, or resolves, a
  non-loopback address;
* `security_guard` fails a test that starts the real macOS `security` tool;
* `sandbox` gives each test a private home and working directory, removes the
  Scout and profile variables from the environment, and replaces the retry wait.

The token, URL and path used here are obviously fake.
"""

import http.server
import ipaddress
import json
import os
import socket
import subprocess
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import scout_request

FAKE_TOKEN = "fake-token-for-tests-only"
FAKE_PATH = "/fake-hook/not-a-real-routine"
RESPONSE_BODY_MARKER = "stub-response-body-marker"
REAL_SECURITY = "/usr/bin/security"
SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "scout_request.py"


# --------------------------------------------------------------------------- guards


def _is_loopback(host: object) -> bool:
    if not isinstance(host, str):
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass
class NetworkLog:
    """What the code under test asked the network layer to do."""

    connection_attempts: list[tuple[Any, Any]] = field(default_factory=list)
    blocked: list[object] = field(default_factory=list)

    def block(self, what: str, target: object) -> None:
        self.blocked.append(target)
        pytest.fail(f"offline test tried to {what} non-loopback target {target!r}")


@pytest.fixture(autouse=True)
def network_guard(monkeypatch: pytest.MonkeyPatch) -> Iterator[NetworkLog]:
    """Fail any test that reaches beyond the loopback interface."""
    log = NetworkLog()
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create_connection = socket.create_connection
    real_getaddrinfo = socket.getaddrinfo

    def check(address: object, what: str) -> None:
        # Unix-socket addresses are plain strings and never leave the machine.
        if isinstance(address, tuple) and not _is_loopback(address[0]):
            log.block(what, address)

    def connect(self: socket.socket, address: Any) -> None:
        check(address, "connect to")
        real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        check(address, "connect to")
        return real_connect_ex(self, address)

    def create_connection(address: Any, timeout: Any = None, *rest: Any, **kwargs: Any) -> Any:
        log.connection_attempts.append((address, timeout))
        return real_create_connection(address, timeout, *rest, **kwargs)

    def getaddrinfo(host: Any, *rest: Any, **kwargs: Any) -> Any:
        if host is not None and not _is_loopback(host):
            log.block("resolve", host)
        return real_getaddrinfo(host, *rest, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield log
    assert not log.blocked, f"non-loopback network use: {log.blocked!r}"


@pytest.fixture(autouse=True)
def security_guard(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[object]]:
    """Fail any test that starts the real `/usr/bin/security`."""
    blocked: list[object] = []
    real_init = subprocess.Popen.__init__
    real_security = os.path.realpath(REAL_SECURITY)

    def guarded_init(self: Any, args: Any, *rest: Any, **kwargs: Any) -> None:
        first = args.split()[0] if isinstance(args, str) else next(iter(args))
        program = os.fsdecode(first)
        if os.path.realpath(program) == real_security:
            blocked.append(args)
            pytest.fail("offline test tried to run the real /usr/bin/security")
        real_init(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", guarded_init)
    yield blocked
    assert not blocked, "the real /usr/bin/security was started"


# -------------------------------------------------------------------------- sandbox


@dataclass
class Sandbox:
    home: Path
    cwd: Path
    waits: list[float]


@pytest.fixture(autouse=True)
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sandbox:
    """Private home and working directory, a clean environment and no real waiting."""
    home = tmp_path / "home"
    cwd = tmp_path / "cwd"
    home.mkdir()
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    for name in ("SCOUT_WEBHOOK_URL", "SCOUT_WEBHOOK_TOKEN", "CLAUDE_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    waits: list[float] = []
    monkeypatch.setattr(scout_request, "_sleep", waits.append)
    return Sandbox(home=home, cwd=cwd, waits=waits)


# ------------------------------------------------------------------- stub webhook


@dataclass
class ReceivedRequest:
    method: str
    path: str
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict[str, Any]:
        decoded = json.loads(self.body.decode("utf-8"))
        assert isinstance(decoded, dict)
        return decoded


class StubWebhook:
    """A loopback HTTP server that records requests and answers as configured."""

    path = FAKE_PATH
    body_marker = RESPONSE_BODY_MARKER

    def __init__(self, port: int = 0) -> None:
        self.status = 200
        self.extra_headers: dict[str, str] = {}
        self.delay_seconds = 0.0
        self.respond = True  # False: read the request, then never answer
        self.drop = False  # True: read the request, then close without answering
        self.on_request: Callable[[], None] | None = None
        self.requests: list[ReceivedRequest] = []
        self.received = threading.Event()
        self._release = threading.Event()
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self._thread.start()

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}{self.path}"

    def close(self) -> None:
        self._release.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def _handler(self) -> type[http.server.BaseHTTPRequestHandler]:
        stub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                stub._handle(self)

            do_GET = do_POST

            def log_message(self, format: str, *args: Any) -> None:
                return None

        return Handler

    def _handle(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        length = int(handler.headers.get("Content-Length", "0"))
        body = handler.rfile.read(length)
        self.requests.append(
            ReceivedRequest(handler.command, handler.path, dict(handler.headers.items()), body)
        )
        self.received.set()
        if self.on_request is not None:
            self.on_request()
        if not self.respond:
            self._release.wait(timeout=30)
        if self.drop or not self.respond:
            handler.close_connection = True
            return
        if self.delay_seconds:
            self._release.wait(timeout=self.delay_seconds)
        payload = b"" if self.status == 204 else RESPONSE_BODY_MARKER.encode("ascii")
        handler.send_response(self.status)
        for name, value in self.extra_headers.items():
            handler.send_header(name, value)
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)


@pytest.fixture
def make_stub() -> Iterator[Callable[..., StubWebhook]]:
    """Start extra stub servers; all are stopped when the test ends."""
    started: list[StubWebhook] = []

    def start(port: int = 0) -> StubWebhook:
        stub = StubWebhook(port)
        started.append(stub)
        return stub

    yield start
    for stub in started:
        stub.close()


@pytest.fixture
def stub(make_stub: Callable[..., StubWebhook]) -> StubWebhook:
    return make_stub()


@pytest.fixture
def closed_port() -> int:
    """A loopback port with nothing listening on it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


# ------------------------------------------------------------------ fake keychain


class FakeKeychain:
    """Stands in for `subprocess.run` so no test reads the real Keychain."""

    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.calls: list[list[str]] = []
        self.options: list[dict[str, Any]] = []

    def run(self, command: list[str], **options: Any) -> "subprocess.CompletedProcess[str]":
        self.calls.append(list(command))
        self.options.append(options)
        account = command[command.index("-a") + 1]
        if account in self.items:
            # Like the real tool: the value followed by one newline.
            return subprocess.CompletedProcess(command, 0, self.items[account] + "\n", "")
        return subprocess.CompletedProcess(command, 44, "", "security: item not found\n")

    def accounts(self) -> list[str]:
        return [command[command.index("-a") + 1] for command in self.calls]


@pytest.fixture
def keychain(monkeypatch: pytest.MonkeyPatch) -> FakeKeychain:
    fake = FakeKeychain()
    monkeypatch.setattr(scout_request.subprocess, "run", fake.run)
    return fake


# ---------------------------------------------------------------------- running


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def combined(self) -> str:
        return self.out + self.err

    def json(self) -> dict[str, Any]:
        decoded = json.loads(self.out)
        assert isinstance(decoded, dict)
        return decoded


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Callable[..., Result]:
    """Call the script's entry function in this process and capture its output."""

    def invoke(*args: str) -> Result:
        capsys.readouterr()
        code = scout_request.main(list(args))
        captured = capsys.readouterr()
        return Result(code, captured.out, captured.err)

    return invoke


@pytest.fixture
def fake_token() -> str:
    return FAKE_TOKEN


@pytest.fixture
def skill_dir() -> Path:
    return SKILL_DIR


@pytest.fixture
def script_path() -> Path:
    return SCRIPT


@pytest.fixture
def configured(stub: StubWebhook, monkeypatch: pytest.MonkeyPatch) -> StubWebhook:
    """Both values supplied through the environment, pointing at the stub."""
    monkeypatch.setenv("SCOUT_WEBHOOK_URL", stub.url)
    monkeypatch.setenv("SCOUT_WEBHOOK_TOKEN", FAKE_TOKEN)
    return stub
