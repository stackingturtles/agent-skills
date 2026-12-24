"""Shared fixtures for the CRAP collector's regression tests."""

import shutil
from pathlib import Path

import pytest

# The fixture project is copied and run by the collector, never collected here.
collect_ignore = ["fixtures"]

FIXTURE_PROJECT = Path(__file__).parent / "fixtures" / "sample_project"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A private, resolved copy of the fixture project."""
    root = tmp_path.resolve() / "project"
    shutil.copytree(FIXTURE_PROJECT, root)
    return root
