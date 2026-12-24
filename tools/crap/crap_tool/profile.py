"""Load the measurement profile and resolve its source and test scope."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import MeasurementError

PROFILE_SCHEMA = 1
_SKIPPED_DIRS = {"__pycache__"}


@dataclass(frozen=True)
class Profile:
    path: Path
    name: str
    component: str
    language: str
    sources: tuple[str, ...]
    tests: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "component": self.component,
            "language": self.language,
            "sources": list(self.sources),
            "tests": list(self.tests),
        }


def _string(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise MeasurementError(f"profile: {key!r} must be a non-empty string")
    return value


def _string_list(data: dict[str, Any], key: str) -> tuple[str, ...]:
    value = data.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise MeasurementError(f"profile: {key!r} must be a non-empty list of strings")
    return tuple(value)


def load_profile(path: Path) -> Profile:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MeasurementError(f"cannot read profile {path}: {exc}") from exc
    if data.get("schema") != PROFILE_SCHEMA:
        raise MeasurementError(f"profile: unsupported schema {data.get('schema')!r}")
    return Profile(
        path=path,
        name=_string(data, "name"),
        component=_string(data, "component"),
        language=_string(data, "language"),
        sources=_string_list(data, "sources"),
        tests=_string_list(data, "tests"),
    )


def _inside(root: Path, path: Path, what: str) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise MeasurementError(f"{what} {path} resolves outside the project root")
    return resolved


def resolve_sources(root: Path, profile: Profile) -> list[Path]:
    """Every production source file in scope, whether or not a test imports it."""
    found: set[Path] = set()
    for pattern in profile.sources:
        found.update(_inside(root, match, "source file") for match in root.glob(pattern))
    files = sorted(path for path in found if path.is_file())
    if not files:
        raise MeasurementError(
            f"no production source files match {list(profile.sources)}; "
            "there is nothing to measure, so no result is reported"
        )
    return files


def resolve_tests(root: Path, profile: Profile) -> tuple[list[Path], list[Path]]:
    """Return the test paths handed to pytest and every file beneath them."""
    paths = []
    for entry in profile.tests:
        path = _inside(root, root / entry, "test path")
        if not path.exists():
            raise MeasurementError(f"test path {entry!r} does not exist; coverage cannot be run")
        paths.append(path)
    files = sorted(
        candidate
        for path in paths
        for candidate in ([path] if path.is_file() else path.rglob("*"))
        if candidate.is_file() and not _SKIPPED_DIRS.intersection(candidate.parts)
    )
    return paths, files
