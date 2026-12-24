"""Run the fixed test and coverage profile, validate it, and write a run directory.

A run directory holds:

* `manifest.json` - status, revision, tool versions and input/artifact hashes
* `pytest.log`, `results.json` - test execution evidence
* `coverage/coverage.json` - raw coverage.py report (plus its data file and rcfile)
* `report.json`, `functions.csv` - full-precision per-function results

`subprocess` is used twice, both times with a resolved executable, a fixed
argument list and no shell: to run the pinned pytest and to read git state.
Those calls carry bandit `nosec` markers (B404, B603) for that reason.
"""

import csv
import os
import platform
import shutil
import subprocess  # nosec B404
import sys
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

from .errors import MeasurementError
from .fsio import (
    claim_run_directory,
    existing_run_directory,
    hash_files,
    read_json,
    sha256_file,
    write_json,
)
from .measure import POLICY, build_report, measure_file
from .profile import Profile, resolve_sources, resolve_tests
from .provider import load_coverage_report

MANIFEST_SCHEMA_VERSION = 1
TEST_TIMEOUT_SECONDS = 900
_TOOL_PACKAGES = ("coverage", "pytest", "pytest-cov", "radon")
_PROJECT_FILES = ("pyproject.toml", "uv.lock")
_PASSTHROUGH_ENV = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
_ARTIFACTS = ("coverage/coverage.json", "results.json", "pytest.log")
_REPORTS = ("report.json", "functions.csv")
_PACKAGE_PARENT = Path(__file__).resolve().parent.parent


def tool_versions() -> dict[str, str]:
    versions = {name: metadata.version(name) for name in _TOOL_PACKAGES}
    versions["python"] = platform.python_version()
    return versions


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git_state(root: Path) -> dict[str, Any]:
    git = shutil.which("git")
    if git is None:
        return {"revision": None, "dirty": None}

    def output(*args: str) -> str | None:
        completed = subprocess.run(  # nosec B603
            [git, "-C", str(root), *args], capture_output=True, text=True, check=False
        )
        return completed.stdout.strip() if completed.returncode == 0 else None

    revision = output("rev-parse", "HEAD")
    status = output("status", "--porcelain") if revision else None
    return {"revision": revision, "dirty": None if status is None else bool(status)}


def _fingerprint(root: Path, profile: Profile) -> dict[str, Any]:
    """Hash everything the measurement depends on."""
    sources = resolve_sources(root, profile)
    _, tests = resolve_tests(root, profile)
    project_files = [root / name for name in _PROJECT_FILES if (root / name).is_file()]
    return {
        "profile": sha256_file(profile.path),
        "project_files": hash_files(root, project_files),
        "sources": hash_files(root, sources),
        "tests": hash_files(root, tests),
    }


def _hash_run_files(run_dir: Path, names: tuple[str, ...]) -> dict[str, str]:
    try:
        return hash_files(run_dir, [run_dir / name for name in names])
    except OSError as exc:
        raise MeasurementError(f"run directory is incomplete: {exc}") from exc


def _write_coveragerc(path: Path, source_dirs: list[Path]) -> None:
    """Fix the coverage profile: branch measurement, full scope, no exclusion pragmas."""
    lines = ["[run]", "branch = True", "source =", *(f"    {d}" for d in source_dirs)]
    lines += ["", "[report]", "exclude_lines =", "partial_branches =", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def _run_tests(root: Path, profile: Profile, run_dir: Path) -> int:
    """Run the complete test profile once under coverage; return pytest's exit code."""
    test_paths, _ = resolve_tests(root, profile)
    source_dirs = sorted({source.parent for source in resolve_sources(root, profile)})
    coverage_dir = run_dir / "coverage"
    home = run_dir / "scratch" / "home"
    coverage_dir.mkdir()
    home.mkdir(parents=True)
    rcfile = coverage_dir / "coveragerc"
    _write_coveragerc(rcfile, source_dirs)

    # A filtered environment: credentials and harness settings are not forwarded.
    env = {name: os.environ[name] for name in _PASSTHROUGH_ENV if name in os.environ}
    env.update(
        HOME=str(home),
        COVERAGE_FILE=str(coverage_dir / ".coverage"),
        PYTHONPATH=os.pathsep.join(str(path) for path in (*source_dirs, _PACKAGE_PARENT)),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
        TZ="UTC",
    )
    command = [
        sys.executable,
        "-m",
        "pytest",
        *(str(path) for path in test_paths),
        f"--rootdir={root}",
        "--import-mode=importlib",
        "-p",
        "no:cacheprovider",
        "-p",
        "crap_tool.pytest_recorder",
        f"--crap-results={run_dir / 'results.json'}",
        *(f"--cov={path}" for path in source_dirs),
        "--cov-branch",
        f"--cov-config={rcfile}",
        f"--cov-report=json:{coverage_dir / 'coverage.json'}",
    ]
    if (root / "pyproject.toml").is_file():
        command += ["-c", str(root / "pyproject.toml")]

    with (run_dir / "pytest.log").open("wb") as log:
        try:
            completed = subprocess.run(  # nosec B603
                command,
                cwd=root,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=TEST_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise MeasurementError(
                f"the test run did not finish within {TEST_TIMEOUT_SECONDS} seconds"
            ) from exc
    return completed.returncode


def _validate_tests(run_dir: Path, returncode: int) -> dict[str, Any]:
    """Reject failed, empty or unreadable test runs; summarize the rest."""
    if returncode != 0:
        raise MeasurementError(
            f"the test run failed (pytest exit code {returncode}); see {run_dir.name}/pytest.log"
        )
    results = read_json(run_dir / "results.json")
    try:
        outcomes = {test["nodeid"]: test["outcome"] for test in results["tests"]}
        exitstatus = results["exitstatus"]
    except (KeyError, TypeError) as exc:
        raise MeasurementError("results.json has an unexpected structure") from exc

    failed = sorted(nodeid for nodeid, outcome in outcomes.items() if outcome == "failed")
    skipped = sorted(nodeid for nodeid, outcome in outcomes.items() if outcome == "skipped")
    passed = sum(outcome == "passed" for outcome in outcomes.values())
    if exitstatus != 0 or failed:
        raise MeasurementError(f"the recorded test run did not succeed; failed tests: {failed}")
    if passed == 0:
        raise MeasurementError("the test run passed no tests; coverage would be meaningless")
    return {
        "total": len(outcomes),
        "passed": passed,
        "skipped": len(skipped),
        "skipped_ids": skipped,
    }


def _build(root: Path, profile: Profile, run_dir: Path, tests: dict[str, Any]) -> dict[str, Any]:
    regions_by_file = load_coverage_report(
        run_dir / "coverage" / "coverage.json", root, metadata.version("coverage")
    )
    measurements = []
    unscored = []
    for source in resolve_sources(root, profile):
        relative = source.relative_to(root).as_posix()
        regions = regions_by_file.get(source)
        if regions is None:
            raise MeasurementError(f"{relative}: missing from the coverage report")
        scored, module_level = measure_file(relative, source.read_text(encoding="utf-8"), regions)
        measurements += scored
        unscored.append(module_level)
    return build_report(profile.to_json(), tool_versions(), tests, measurements, unscored)


def _write_reports(run_dir: Path, report: dict[str, Any]) -> dict[str, str]:
    write_json(run_dir / "report.json", report)
    functions = report["functions"]
    with (run_dir / "functions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(functions[0]))
        writer.writeheader()
        writer.writerows(functions)
    return _hash_run_files(run_dir, _REPORTS)


def collect(root: Path, profile: Profile, output: str | None) -> tuple[Path, dict[str, Any]]:
    """Collect fresh coverage into a new run directory and score every function."""
    inputs = _fingerprint(root, profile)  # also proves there is something to measure
    run_dir = claim_run_directory(root, output)
    manifest: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "status": "in-progress",
        "created_at": _now(),
        "profile": profile.to_json(),
        "policy": POLICY,
        "git": _git_state(root),
        "tools": tool_versions(),
        "platform": platform.platform(),
        "inputs": inputs,
    }
    manifest_path = run_dir / "manifest.json"
    write_json(manifest_path, manifest)
    try:
        tests = _validate_tests(run_dir, _run_tests(root, profile, run_dir))
        if _fingerprint(root, profile) != inputs:
            raise MeasurementError("source, test or project files changed during collection")
        report = _build(root, profile, run_dir, tests)
    except MeasurementError as exc:
        write_json(manifest_path, {**manifest, "status": "invalid", "reason": str(exc)})
        raise
    manifest.update(
        status="complete",
        completed_at=_now(),
        outcome=report["outcome"],
        artifacts=_hash_run_files(run_dir, _ARTIFACTS),
        reports=_write_reports(run_dir, report),
    )
    write_json(manifest_path, manifest)
    return run_dir, report


def regenerate(root: Path, profile: Profile, run: str) -> tuple[Path, dict[str, Any]]:
    """Rebuild the reports of a completed run without rerunning tests.

    Rejected when the run is incomplete, was produced under a different profile,
    policy or toolchain, or when its inputs or raw artifacts have changed.
    """
    run_dir = existing_run_directory(root, run)
    manifest_path = run_dir / "manifest.json"
    manifest = read_json(manifest_path)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise MeasurementError("manifest.json is not a supported collection manifest")
    if manifest.get("status") != "complete":
        raise MeasurementError(
            f"the collection is {manifest.get('status')!r}, not complete; collect again"
        )
    expected = {
        "profile": profile.to_json(),
        "policy": POLICY,
        "tools": tool_versions(),
        "inputs": _fingerprint(root, profile),
        "artifacts": _hash_run_files(run_dir, _ARTIFACTS),
    }
    stale = sorted(key for key, value in expected.items() if manifest.get(key) != value)
    if stale:
        raise MeasurementError(
            f"the collection no longer matches the current {', '.join(stale)}; collect again"
        )
    report = _build(root, profile, run_dir, _validate_tests(run_dir, 0))
    manifest.update(
        outcome=report["outcome"], regenerated_at=_now(), reports=_write_reports(run_dir, report)
    )
    write_json(manifest_path, manifest)
    return run_dir, report
