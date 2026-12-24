#!/usr/bin/env python3
"""Run scout-research's sender once against a local stub webhook and record the result.

    run_with_stub.py --journey NAME [stub options] [expectations] -- SCRIPT ARGUMENTS

The sender is started as a real child process, the way an agent starts it. Its
environment is built here from scratch: a throwaway home and working directory,
and SCOUT_WEBHOOK_URL / SCOUT_WEBHOOK_TOKEN always set to fake values that point
at a loopback stub. Because both variables are always set, the child never reads
the Keychain and can never reach the real Scout webhook.

One JSON evidence document is printed and saved under build/verification/.
Exit status: 0 when every stated expectation held, 1 when one did not, 2 for a
usage error. Standard library only; Python 3.10 or newer.
"""

import argparse
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
SENDER = REPO_ROOT / "scout-research" / "scripts" / "scout_request.py"
EVIDENCE_DIR = REPO_ROOT / "build" / "verification"
FAKE_TOKEN = "verify-fake-token-not-a-secret"
FAKE_PATH = "/verify-hook/not-a-real-routine"
REJECTED_URL = f"ftp://127.0.0.1{FAKE_PATH}"
RESPONSE_BODY = "verify-stub-response-body"
PASSTHROUGH = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
CHILD_TIMEOUT_SECONDS = 60


class Stub:
    """A loopback HTTP server that records requests and answers with one fixed status."""

    def __init__(self, status: int, respond: bool = True, location: str | None = None) -> None:
        self.status = status
        self.respond = respond
        self.location = location
        self.requests: list[dict[str, Any]] = []
        self._release = threading.Event()
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}{FAKE_PATH}"

    def close(self) -> None:
        self._release.set()
        self._server.shutdown()
        self._server.server_close()

    def _handler(self) -> type[http.server.BaseHTTPRequestHandler]:
        stub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                stub.handle(self)

            do_GET = do_POST

            def log_message(self, format: str, *args: Any) -> None:
                return None

        return Handler

    def handle(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        body = handler.rfile.read(int(handler.headers.get("Content-Length", "0")))
        try:
            decoded: Any = json.loads(body.decode("utf-8"))
        except ValueError:
            decoded = None
        self.requests.append(
            {
                "method": handler.command,
                "path_is_the_configured_path": handler.path == FAKE_PATH,
                "content_type": handler.headers.get("Content-Type"),
                "authorization_is_bearer_fake_token": handler.headers.get("Authorization")
                == f"Bearer {FAKE_TOKEN}",
                "body": decoded,
            }
        )
        if not self.respond:
            self._release.wait(timeout=CHILD_TIMEOUT_SECONDS)
            handler.close_connection = True
            return
        payload = b"" if self.status == 204 else RESPONSE_BODY.encode("ascii")
        handler.send_response(self.status)
        if self.location:
            handler.send_header("Location", self.location)
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)


def unused_loopback_url() -> str:
    """An address on which nothing is listening."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}{FAKE_PATH}"


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--journey", required=True, help="name used for the evidence file")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", type=int, default=200, help="status the stub answers with")
    mode.add_argument("--no-response", action="store_true", help="stub reads, never answers")
    mode.add_argument("--not-listening", action="store_true", help="nothing listens at the URL")
    mode.add_argument("--rejected-url", action="store_true", help="configure a non-https URL")
    parser.add_argument("--redirect", action="store_true", help="add a Location to a second stub")
    parser.add_argument("--profile", help="set CLAUDE_CONFIG_DIR to this name under the temp home")
    parser.add_argument("--expect-exit", type=int, help="exit code the sender must return")
    parser.add_argument("--expect-requests", type=int, help="requests the stub must receive")
    parser.add_argument("sender_arguments", nargs=argparse.REMAINDER, help="after --")
    args = parser.parse_args(argv)
    if args.sender_arguments[:1] == ["--"]:
        args.sender_arguments = args.sender_arguments[1:]
    if not args.sender_arguments:
        parser.error("give the sender's arguments after --")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", args.journey) or args.journey.startswith("."):
        parser.error("--journey may hold only letters, digits, dots, dashes and underscores")
    return args


def child_environment(home: Path, url: str, profile: str | None) -> dict[str, str]:
    """A clean environment in which both Scout variables are always set to fake values."""
    environment = {name: os.environ[name] for name in PASSTHROUGH if name in os.environ}
    environment.update(HOME=str(home), SCOUT_WEBHOOK_URL=url, SCOUT_WEBHOOK_TOKEN=FAKE_TOKEN)
    if profile:
        environment["CLAUDE_CONFIG_DIR"] = str(home / profile)
    return environment


def run_journey(args: argparse.Namespace) -> dict[str, Any]:
    target = Stub(200) if args.redirect else None
    stub = None
    if args.not_listening:
        url = unused_loopback_url()
    elif args.rejected_url:
        url = REJECTED_URL
    else:
        stub = Stub(args.status, not args.no_response, target.url if target else None)
        url = stub.url
    command = [sys.executable, str(SENDER), *args.sender_arguments]
    try:
        with tempfile.TemporaryDirectory(prefix="verify-scout-") as scratch:
            home, cwd = Path(scratch, "home"), Path(scratch, "cwd")
            home.mkdir()
            cwd.mkdir()
            started = time.monotonic()
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=child_environment(home, url, args.profile),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
                timeout=CHILD_TIMEOUT_SECONDS,
            )
            seconds = round(time.monotonic() - started, 2)
            new_files = sorted(
                path.relative_to(scratch).as_posix()
                for root in (home, cwd)
                for path in root.rglob("*")
            )
    finally:
        for server in (stub, target):
            if server is not None:
                server.close()
    output = completed.stdout + completed.stderr
    return {
        "journey": args.journey,
        "sender_arguments": args.sender_arguments,
        "profile": args.profile,
        "exit_code": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "seconds": seconds,
        "requests": stub.requests if stub else [],
        "redirect_target_requests": len(target.requests) if target else None,
        "leaked": [
            name
            for name, value in (("token", FAKE_TOKEN), ("url", url), ("path", FAKE_PATH))
            if value in output
        ],
        "response_body_printed": RESPONSE_BODY in output,
        "new_files": new_files,
    }


def failures(evidence: dict[str, Any], args: argparse.Namespace) -> list[str]:
    """Every expectation the run broke. Leaks and stray files always count."""
    found = []
    if args.expect_exit is not None and evidence["exit_code"] != args.expect_exit:
        found.append(f"exit code {evidence['exit_code']}, expected {args.expect_exit}")
    received = len(evidence["requests"])
    if args.expect_requests is not None and received != args.expect_requests:
        found.append(f"{received} requests received, expected {args.expect_requests}")
    if evidence["redirect_target_requests"]:
        found.append("the redirect target received a request")
    if evidence["leaked"]:
        found.append(f"output contains the fake {', '.join(evidence['leaked'])}")
    if evidence["response_body_printed"]:
        found.append("output contains the response body")
    if evidence["new_files"]:
        found.append(f"files were created: {evidence['new_files']}")
    return found


def main(argv: list[str] | None = None) -> int:
    args = parse_arguments(sys.argv[1:] if argv is None else argv)
    if not SENDER.is_file():
        print(f"error: sender not found at {SENDER}", file=sys.stderr)
        return 2
    evidence = run_journey(args)
    evidence["failures"] = failures(evidence, args)
    evidence["verdict"] = "fail" if evidence["failures"] else "pass"
    document = json.dumps(evidence, indent=2, ensure_ascii=False)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / f"{args.journey}.json").write_text(document + "\n", encoding="utf-8")
    print(document)
    return 1 if evidence["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
