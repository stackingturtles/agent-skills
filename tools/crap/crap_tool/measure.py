"""Join the function inventory to coverage regions and build the report.

Coverage basis (profile `python-coveragepy-branch-v1`):

* `branch` - covered branch outcomes / branch outcomes that coverage.py
  assigns to the function's own region.
* `statement-fallback` - used only when the function has no branch outcomes
  at all: executed statements / statements in its region. It is recorded per
  function and never presented as branch coverage.
"""

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from .errors import MeasurementError
from .inventory import FunctionRecord, discover_functions
from .provider import MODULE_REGION, Region
from .scoring import THRESHOLD, crap_score, passes_gate

REPORT_SCHEMA_VERSION = 1
COMPLEXITY_CONVENTION = "radon-cc-own-v1"
POLICY: dict[str, Any] = {
    "threshold": THRESHOLD,
    "rule": "every function must score strictly below the threshold, unrounded",
    "exclusions": [],
    "ratchet": False,
}


@dataclass(frozen=True)
class FunctionMeasurement:
    path: str
    record: FunctionRecord
    coverage_basis: str
    covered: int
    total: int
    crap: Fraction

    @property
    def identity(self) -> str:
        return f"{self.path}::{self.record.identity}"

    @property
    def passes(self) -> bool:
        return passes_gate(self.crap)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.identity,
            "path": self.path,
            "qualname": self.record.qualname,
            "kind": self.record.kind,
            "async": self.record.is_async,
            "start_line": self.record.start_line,
            "end_line": self.record.end_line,
            "complexity": self.record.complexity,
            "coverage_basis": self.coverage_basis,
            "covered": self.covered,
            "total": self.total,
            "coverage": self.covered / self.total,
            "crap": float(self.crap),
            "crap_exact": f"{self.crap.numerator}/{self.crap.denominator}",
            "passes": self.passes,
        }


def _measure_function(path: str, record: FunctionRecord, region: Region) -> FunctionMeasurement:
    where = f"{path}:{record.start_line} ({record.qualname})"
    if region.start_line != record.start_line:
        raise MeasurementError(
            f"{where}: coverage region starts at line {region.start_line}; ambiguous mapping"
        )
    outside = sorted(
        line
        for line in region.lines | region.branch_source_lines
        if not record.start_line < line <= record.end_line
    )
    if outside:
        raise MeasurementError(f"{where}: region has lines outside the function: {outside}")

    if region.num_branches:
        basis, covered, total = "branch", region.covered_branches, region.num_branches
    elif region.num_statements:
        basis, covered, total = (
            "statement-fallback",
            region.covered_statements,
            region.num_statements,
        )
    else:
        raise MeasurementError(
            f"{where}: unsupported construct: no measurable statements or branches"
        )
    return FunctionMeasurement(
        path=path,
        record=record,
        coverage_basis=basis,
        covered=covered,
        total=total,
        crap=crap_score(record.complexity, covered, total),
    )


def _module_level_json(path: str, region: Region) -> dict[str, Any]:
    return {
        "path": path,
        "kind": "module-level",
        "reason": "code outside every function is not a function and is not scored",
        "statements": region.num_statements,
        "covered_statements": region.covered_statements,
        "branches": region.num_branches,
        "covered_branches": region.covered_branches,
    }


def measure_file(
    path: str, source: str, regions: dict[str, Region]
) -> tuple[list[FunctionMeasurement], dict[str, Any]]:
    """Score every function in one source file.

    Returns the measurements and the unscored module-level region.
    """
    remaining = dict(regions)
    module_region = remaining.pop(MODULE_REGION, None)
    if module_region is None:
        raise MeasurementError(f"{path}: coverage report has no module-level region")

    claimed = set(module_region.lines)
    measurements = []
    for record in discover_functions(source, path):
        region = remaining.pop(record.provider_name, None)
        if region is None:
            raise MeasurementError(
                f"{path}:{record.start_line} ({record.qualname}): no coverage region for function"
            )
        if claimed & region.lines:
            raise MeasurementError(
                f"{path}:{record.start_line} ({record.qualname}): "
                f"lines {sorted(claimed & region.lines)} are assigned to more than one region"
            )
        claimed |= region.lines
        measurements.append(_measure_function(path, record, region))
    if remaining:
        raise MeasurementError(
            f"{path}: coverage regions without a matching function: {sorted(remaining)}"
        )
    return measurements, _module_level_json(path, module_region)


def build_report(
    profile: dict[str, Any],
    tools: dict[str, str],
    tests: dict[str, Any],
    measurements: list[FunctionMeasurement],
    unscored: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the deterministic, full-precision report."""
    ordered = sorted(measurements, key=lambda m: (m.path, m.record.start_line))
    identities = [m.identity for m in ordered]
    if len(set(identities)) != len(identities):
        raise MeasurementError("function identities are not unique")
    if not ordered:
        raise MeasurementError("the measurement scope contains no functions; nothing was scored")

    failing = [m for m in ordered if not m.passes]
    worst = max(ordered, key=lambda m: m.crap)
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "profile": {
            **profile,
            "complexity": COMPLEXITY_CONVENTION,
            "coverage_basis": "branch",
            "coverage_fallback": "statement-fallback (functions with no branch outcomes)",
        },
        "policy": POLICY,
        "tools": tools,
        "tests": tests,
        "functions": [m.to_json() for m in ordered],
        "unscored_regions": sorted(unscored, key=lambda region: region["path"]),
        "rollup": {
            "function_count": len(ordered),
            "failing_count": len(failing),
            "failing_ids": [m.identity for m in failing],
            "max_crap": float(worst.crap),
            "max_crap_id": worst.identity,
        },
        "outcome": "gate-failed" if failing else "pass",
    }
