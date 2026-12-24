"""Hashing, JSON output and ownership of run directories."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import MeasurementError

RUNS_DIRNAME = "coverage"  # run directories live in <project root>/coverage/


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_files(root: Path, paths: list[Path]) -> dict[str, str]:
    """Map each path (relative to `root`, POSIX form) to its SHA-256."""
    return {path.relative_to(root).as_posix(): sha256_file(path) for path in sorted(paths)}


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MeasurementError(f"cannot read {path.name}: {exc}") from exc


def _runs_root(root: Path) -> Path:
    return root.resolve() / RUNS_DIRNAME


def _resolve_inside_runs_root(root: Path, candidate: str) -> Path:
    """Resolve `candidate` (following symlinks) and require it to be a run directory path."""
    resolved = (root / candidate).resolve()
    runs_root = _runs_root(root)
    if resolved == runs_root or not resolved.is_relative_to(runs_root):
        raise MeasurementError(
            f"unsafe run directory {candidate!r}: it must resolve to a directory "
            f"inside {RUNS_DIRNAME}/ in the project root"
        )
    return resolved


def claim_run_directory(root: Path, output: str | None) -> Path:
    """Create and return a new run directory that this collection owns.

    The directory must not exist yet and must resolve inside `coverage/`.
    """
    if output is None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        output = f"{RUNS_DIRNAME}/crap-run-{stamp}-{os.getpid()}"
    run_dir = _resolve_inside_runs_root(root, output)
    run_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        run_dir.mkdir()
    except FileExistsError as exc:
        raise MeasurementError(
            f"run directory {output!r} already exists; each collection needs a new directory"
        ) from exc
    if run_dir.resolve() != run_dir:
        raise MeasurementError(f"run directory {output!r} changed while it was being created")
    return run_dir


def existing_run_directory(root: Path, run: str) -> Path:
    """Return an existing run directory, validated to be inside `coverage/`."""
    run_dir = _resolve_inside_runs_root(root, run)
    if not run_dir.is_dir():
        raise MeasurementError(f"run directory {run!r} does not exist")
    return run_dir
