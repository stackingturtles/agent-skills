#!/usr/bin/env python3
"""Scan every tracked and untracked (not ignored) file for text that must not be published.

    scan_candidate.py

Rules: a webhook host name, a UUID-shaped routine id, a Slack channel id, an
absolute path inside somebody's home directory, and a token value in one of two
recognisable places: after the word Bearer, or assigned to SCOUT_WEBHOOK_TOKEN.
A token value here means 20 or more token characters with at least one digit, so
the repository's fake test values and placeholders do not match. A bare token
with nothing recognisable around it cannot be detected.

A hit is reported as `rule file:line` only; the matching text is never printed,
in case it is real.
Exit status: 0 when clean, 1 when anything was found. Needs `git` on PATH.
Standard library only; Python 3.10 or newer.
"""

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

TOKEN_VALUE = r"(?=[A-Za-z0-9._~+/=-]*[0-9])[A-Za-z0-9._~+/=-]{20,}"

# Assembled in pieces so that this file does not match its own rules.
RULES = {
    "webhook-host": re.compile(re.escape("cursor" + "." + "sh")),
    "uuid": re.compile("-".join(f"[0-9a-f]{{{length}}}" for length in (8, 4, 4, 4, 12))),
    "slack-channel-id": re.compile(r"\bC(?=[A-Z0-9]*[0-9])[A-Z0-9]{8,11}\b"),
    "home-path": re.compile("/(?:Users|home)" + r"/[A-Za-z0-9._-]+/"),
    "token-value": re.compile(
        r"(?:Bearer\s+|SCOUT_WEBHOOK_TOKEN[\"']?\]?\s*[=:]\s*[\"']?)" + TOKEN_VALUE
    ),
}


def candidate_files() -> list[Path]:
    listed = subprocess.run(
        [
            "git",
            "-C",
            str(REPO_ROOT),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    paths = (REPO_ROOT / name for name in listed.stdout.split("\0") if name)
    return sorted(path for path in paths if path.is_file())


def scan(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return [f"not-text {path.relative_to(REPO_ROOT)}"]
    return [
        f"{rule} {path.relative_to(REPO_ROOT)}:{number}"
        for number, line in enumerate(lines, start=1)
        for rule, pattern in RULES.items()
        if pattern.search(line)
    ]


def main() -> int:
    files = candidate_files()
    hits = [hit for path in files for hit in scan(path)]
    for hit in hits:
        print(hit)
    print(f"scanned {len(files)} files, {len(hits)} hits")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
