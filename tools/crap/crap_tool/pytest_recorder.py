"""pytest plugin that records each test's identity and outcome as JSON.

Loaded only by the collector (`-p crap_tool.pytest_recorder`), so the
measurement can reject failed, empty or interrupted runs and list skips.
"""

import json
from pathlib import Path

import pytest

_RANK = {"passed": 0, "skipped": 1, "failed": 2}


class Recorder:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._outcomes: dict[str, str] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when != "call" and report.outcome == "passed":
            return  # a passing setup or teardown says nothing about the test itself
        previous = self._outcomes.get(report.nodeid, "passed")
        self._outcomes[report.nodeid] = max(previous, report.outcome, key=_RANK.__getitem__)

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        tests = [
            {"nodeid": nodeid, "outcome": outcome}
            for nodeid, outcome in sorted(self._outcomes.items())
        ]
        payload = {"exitstatus": int(exitstatus), "tests": tests}
        self._path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--crap-results", default=None, help="write test outcomes to this JSON file")


def pytest_configure(config: pytest.Config) -> None:
    path = config.getoption("--crap-results")
    if path:
        config.pluginmanager.register(Recorder(Path(path)), "crap-recorder")
