"""Read and validate coverage.py's JSON report (format 3, function regions).

Only branch counts that coverage.py itself assigns to a function region are
used. Nothing is inferred from file totals, and anything unexpected in the
report makes the measurement invalid rather than being read as zero or full
coverage.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import MeasurementError

SUPPORTED_FORMAT = 3
MODULE_REGION = ""  # coverage.py's name for code outside every function


@dataclass(frozen=True)
class Region:
    name: str
    start_line: int
    executed_lines: frozenset[int]
    missing_lines: frozenset[int]
    covered_branches: int
    num_branches: int
    branch_source_lines: frozenset[int]

    @property
    def num_statements(self) -> int:
        return len(self.executed_lines) + len(self.missing_lines)

    @property
    def covered_statements(self) -> int:
        return len(self.executed_lines)

    @property
    def lines(self) -> frozenset[int]:
        return self.executed_lines | self.missing_lines


def _int_list(value: Any, what: str) -> list[int]:
    if not isinstance(value, list) or any(type(item) is not int for item in value):
        raise MeasurementError(f"{what} is not a list of integers")
    return value


def _arc_list(value: Any, what: str) -> list[tuple[int, int]]:
    if not isinstance(value, list):
        raise MeasurementError(f"{what} is not a list of arcs")
    arcs = []
    for item in value:
        pair = _int_list(item, what)
        if len(pair) != 2:
            raise MeasurementError(f"{what} contains a malformed arc: {item!r}")
        arcs.append((pair[0], pair[1]))
    return arcs


def _parse_region(name: str, raw: Any, where: str) -> Region:
    executed = _int_list(raw["executed_lines"], f"{where}: executed_lines")
    missing = _int_list(raw["missing_lines"], f"{where}: missing_lines")
    excluded = _int_list(raw["excluded_lines"], f"{where}: excluded_lines")
    executed_arcs = _arc_list(raw["executed_branches"], f"{where}: executed_branches")
    missing_arcs = _arc_list(raw["missing_branches"], f"{where}: missing_branches")
    summary = raw["summary"]
    start_line = raw["start_line"]

    if excluded:
        raise MeasurementError(
            f"{where}: lines {sorted(excluded)} are excluded from coverage; "
            "the project CRAP policy allows no exclusions"
        )
    if type(start_line) is not int or start_line < 1:
        raise MeasurementError(f"{where}: invalid start_line {start_line!r}")
    if set(executed) & set(missing):
        raise MeasurementError(f"{where}: a line is both executed and missing")
    reported = (
        summary["num_statements"],
        summary["covered_lines"],
        summary["num_branches"],
        summary["covered_branches"],
    )
    counted = (
        len(executed) + len(missing),
        len(executed),
        len(executed_arcs) + len(missing_arcs),
        len(executed_arcs),
    )
    if reported != counted:
        raise MeasurementError(
            f"{where}: summary counters {reported} disagree with listed lines and arcs {counted}"
        )
    return Region(
        name=name,
        start_line=start_line,
        executed_lines=frozenset(executed),
        missing_lines=frozenset(missing),
        covered_branches=len(executed_arcs),
        num_branches=len(executed_arcs) + len(missing_arcs),
        branch_source_lines=frozenset(source for source, _ in executed_arcs + missing_arcs),
    )


def _check_meta(meta: Any, expected_version: str) -> None:
    if meta["format"] != SUPPORTED_FORMAT:
        raise MeasurementError(
            f"coverage JSON format {meta['format']!r} is not supported (need {SUPPORTED_FORMAT})"
        )
    if meta["version"] != expected_version:
        raise MeasurementError(
            f"coverage report was written by coverage {meta['version']!r}, "
            f"but the pinned environment has {expected_version!r}"
        )
    if meta["branch_coverage"] is not True:
        raise MeasurementError("coverage report was collected without branch measurement")


def load_coverage_report(
    report_path: Path, root: Path, expected_version: str
) -> dict[Path, dict[str, Region]]:
    """Return function regions per resolved source file path."""
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MeasurementError(f"cannot read coverage report {report_path.name}: {exc}") from exc

    files: dict[Path, dict[str, Region]] = {}
    try:
        _check_meta(data["meta"], expected_version)
        for filename, entry in data["files"].items():
            files[(root / filename).resolve()] = {
                name: _parse_region(name, raw, f"{filename} region {name!r}")
                for name, raw in entry["functions"].items()
            }
    except (KeyError, TypeError, AttributeError) as exc:
        raise MeasurementError(
            f"coverage report has an unexpected structure ({type(exc).__name__}: {exc})"
        ) from exc
    return files
