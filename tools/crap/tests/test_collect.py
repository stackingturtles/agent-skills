"""End-to-end collection against the real pinned pytest, coverage.py and radon.

Every test copies the fixture project, so nothing here measures or touches the
repository's own skills.
"""

import csv
import json
import os
from pathlib import Path

import pytest
from crap_tool.cli import DEFAULT_PROFILE, EXIT_GATE_FAILED, EXIT_INVALID, EXIT_OK, main
from crap_tool.profile import load_profile

# (complexity, coverage basis, covered, total, exact CRAP) for the unmodified fixture.
EXPECTED = {
    "src/sample.py::branchless": (1, "statement-fallback", 1, 1, "1/1"),
    "src/sample.py::two_way": (2, "branch", 1, 2, "5/2"),
    "src/sample.py::never_called": (5, "branch", 0, 6, "30/1"),
    "src/sample.py::outer": (2, "statement-fallback", 2, 2, "2/1"),
    "src/sample.py::outer.inner": (2, "branch", 1, 2, "5/2"),
    "src/sample.py::uncovered_boolean": (3, "statement-fallback", 0, 1, "12/1"),
    "src/sample.py::Thing.__init__": (1, "statement-fallback", 1, 1, "1/1"),
    "src/sample.py::Thing.doubled": (1, "statement-fallback", 1, 1, "1/1"),
    "src/sample.py::Thing.doubled#2": (2, "branch", 0, 2, "6/1"),
    "src/sample.py::Thing.pick": (4, "branch", 1, 2, "6/1"),
    "src/sample.py::Thing.later": (2, "statement-fallback", 0, 4, "6/1"),
    "src/sample.py::pragma_marked": (2, "branch", 1, 2, "5/2"),
    "src/unimported.py::lonely": (2, "branch", 0, 2, "6/1"),
}

COVER_NEVER_CALLED = """\
import sample


def test_never_called_paths():
    assert sample.never_called(1, 1) == 1
    assert sample.never_called(2, 0) == 2
    assert sample.never_called(9, 0) == 0
"""


def run(project: Path, *args: str) -> int:
    return main(["--root", str(project), "--profile", str(project / "profile.toml"), *args])


def collect(project: Path, name: str = "run") -> tuple[int, Path]:
    return run(project, "collect", "--output", f"coverage/{name}"), project / "coverage" / name


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def add_test(project: Path, name: str, body: str) -> None:
    (project / "tests" / name).write_text(body, encoding="utf-8")


def test_real_provider_scores_every_function_and_exactly_thirty_fails(project, capsys):
    code, run_dir = collect(project)

    assert code == EXIT_GATE_FAILED
    report = load(run_dir / "report.json")
    measured = {
        f["id"]: (f["complexity"], f["coverage_basis"], f["covered"], f["total"], f["crap_exact"])
        for f in report["functions"]
    }
    assert measured == EXPECTED
    assert report["outcome"] == "gate-failed"
    assert report["rollup"]["failing_ids"] == ["src/sample.py::never_called"]
    assert report["rollup"]["max_crap"] == 30.0
    assert [f["id"] for f in report["functions"] if not f["passes"]] == [
        "src/sample.py::never_called"
    ]
    out = capsys.readouterr().out
    assert "FAIL crap=30.0 complexity=5 covered=0/6 (branch) src/sample.py::never_called" in out
    assert "crap: outcome: GATE FAILED (need < 30)" in out


def test_unimported_files_and_module_level_code_are_accounted_for(project):
    _, run_dir = collect(project)
    report = load(run_dir / "report.json")
    assert [(r["path"], r["kind"]) for r in report["unscored_regions"]] == [
        ("src/sample.py", "module-level"),
        ("src/unimported.py", "module-level"),
    ]
    unimported = report["unscored_regions"][1]
    assert (unimported["statements"], unimported["covered_statements"]) == (1, 0)


def test_exclusion_pragmas_do_not_remove_code_from_the_measurement(project):
    _, run_dir = collect(project)
    raw = load(run_dir / "coverage" / "coverage.json")
    (sample,) = [entry for name, entry in raw["files"].items() if name.endswith("sample.py")]
    marked = sample["functions"]["pragma_marked"]
    assert marked["excluded_lines"] == []
    assert marked["summary"]["num_branches"] == 2


def test_run_directory_holds_test_evidence_provenance_and_the_csv_inventory(project):
    _, run_dir = collect(project)

    manifest = load(run_dir / "manifest.json")
    assert manifest["status"] == "complete"
    assert manifest["outcome"] == "gate-failed"
    assert manifest["policy"]["threshold"] == 30
    assert set(manifest["tools"]) == {"coverage", "pytest", "pytest-cov", "radon", "python"}
    assert set(manifest["inputs"]["sources"]) == {"src/sample.py", "src/unimported.py"}
    assert set(manifest["inputs"]["tests"]) == {"tests/test_sample.py"}
    assert set(manifest["artifacts"]) == {"coverage/coverage.json", "results.json", "pytest.log"}
    assert set(manifest["reports"]) == {"report.json", "functions.csv"}
    assert set(manifest["git"]) == {"revision", "dirty"}

    report = load(run_dir / "report.json")
    assert report["tests"] == {
        "total": 2,
        "passed": 1,
        "skipped": 1,
        "skipped_ids": ["tests/test_sample.py::test_skipped"],
    }
    assert report["tools"] == manifest["tools"]

    with (run_dir / "functions.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["id"] for row in rows] == [f["id"] for f in report["functions"]]
    assert rows[2]["crap_exact"] == "30/1"
    assert rows[2]["passes"] == "False"


def test_gate_passes_once_the_function_at_thirty_is_tested(project, capsys):
    add_test(project, "test_more.py", COVER_NEVER_CALLED)

    code, run_dir = collect(project)

    assert code == EXIT_OK
    report = load(run_dir / "report.json")
    never_called = report["functions"][2]
    assert never_called["id"] == "src/sample.py::never_called"
    assert never_called["coverage_basis"] == "branch"
    assert never_called["crap"] < 30
    assert report["outcome"] == "pass"
    assert report["rollup"]["failing_count"] == 0
    assert "crap: outcome: pass" in capsys.readouterr().out


def test_tests_run_with_a_filtered_environment_and_a_private_home(project, monkeypatch):
    monkeypatch.setenv("CRAP_FIXTURE_CREDENTIAL", "must-not-be-forwarded")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/somewhere/else")
    add_test(
        project,
        "test_environment.py",
        "import os\n\n\n"
        "def test_environment_is_filtered():\n"
        "    assert 'CRAP_FIXTURE_CREDENTIAL' not in os.environ\n"
        "    assert 'CLAUDE_CONFIG_DIR' not in os.environ\n"
        "    assert os.environ['HOME'].endswith('coverage/run/scratch/home')\n",
    )
    add_test(project, "test_more.py", COVER_NEVER_CALLED)

    code, _ = collect(project)

    assert code == EXIT_OK


def test_failing_tests_invalidate_the_measurement(project, capsys):
    add_test(project, "test_broken.py", "def test_broken():\n    assert False\n")

    code, run_dir = collect(project)

    assert code == EXIT_INVALID
    err = capsys.readouterr().err
    assert "INVALID measurement: the test run failed (pytest exit code 1)" in err
    manifest = load(run_dir / "manifest.json")
    assert manifest["status"] == "invalid"
    assert "test run failed" in manifest["reason"]
    assert not (run_dir / "report.json").exists()


def test_a_run_that_passes_no_tests_is_invalid(project, capsys):
    (project / "tests" / "test_sample.py").write_text(
        "import pytest\n\n\n"
        "@pytest.mark.skip(reason='all skipped')\n"
        "def test_nothing():\n"
        "    pass\n",
        encoding="utf-8",
    )

    code, run_dir = collect(project)

    assert code == EXIT_INVALID
    assert "passed no tests" in capsys.readouterr().err
    assert not (run_dir / "report.json").exists()


def test_an_empty_test_directory_is_invalid(project, capsys):
    (project / "tests" / "test_sample.py").unlink()

    code, _ = collect(project)

    assert code == EXIT_INVALID
    assert "the test run failed (pytest exit code 5)" in capsys.readouterr().err


def test_source_edited_during_collection_invalidates_the_measurement(project, capsys):
    add_test(
        project,
        "test_edits_source.py",
        "from pathlib import Path\n\n\n"
        "def test_edits_source():\n"
        "    target = Path(__file__).parent.parent / 'src' / 'unimported.py'\n"
        "    target.write_text(target.read_text() + '\\n# edited mid-run\\n')\n",
    )

    code, run_dir = collect(project)

    assert code == EXIT_INVALID
    assert "changed during collection" in capsys.readouterr().err
    assert load(run_dir / "manifest.json")["status"] == "invalid"


def test_unsupported_construct_invalidates_instead_of_being_skipped(project, capsys):
    with (project / "src" / "unimported.py").open("a", encoding="utf-8") as handle:
        handle.write("\n\ndef oneliner(value): return 1 if value else 2\n")

    code, run_dir = collect(project)

    assert code == EXIT_INVALID
    assert "unsupported construct" in capsys.readouterr().err
    assert not (run_dir / "report.json").exists()


def test_nothing_to_measure_is_reported_as_invalid_and_creates_no_run(project, capsys):
    for source in (project / "src").glob("*.py"):
        source.unlink()

    code, run_dir = collect(project)

    assert code == EXIT_INVALID
    assert "no production source files match ['src/*.py']" in capsys.readouterr().err
    assert not run_dir.exists()


def test_missing_test_path_is_invalid_and_creates_no_run(project, capsys):
    for test in (project / "tests").iterdir():
        test.unlink()
    (project / "tests").rmdir()

    code, run_dir = collect(project)

    assert code == EXIT_INVALID
    assert "test path 'tests' does not exist" in capsys.readouterr().err
    assert not run_dir.exists()


def test_default_run_directory_is_new_and_inside_coverage(project):
    add_test(project, "test_more.py", COVER_NEVER_CALLED)

    assert run(project, "collect") == EXIT_OK

    (run_dir,) = (project / "coverage").iterdir()
    assert run_dir.name.startswith("crap-run-")
    assert (run_dir / "report.json").is_file()


def test_existing_output_directory_is_never_overwritten(project, capsys):
    existing = project / "coverage" / "run"
    existing.mkdir(parents=True)
    (existing / "keep.txt").write_text("another run", encoding="utf-8")

    code, _ = collect(project)

    assert code == EXIT_INVALID
    assert "already exists" in capsys.readouterr().err
    assert [path.name for path in existing.iterdir()] == ["keep.txt"]


@pytest.mark.parametrize(
    "output", ["elsewhere/run", "coverage", "coverage/../src/run", "/nonexistent-root/crap"]
)
def test_output_outside_the_coverage_directory_is_refused(project, capsys, output):
    code = run(project, "collect", "--output", output)

    assert code == EXIT_INVALID
    assert "unsafe run directory" in capsys.readouterr().err
    assert not (project / "elsewhere").exists()
    assert not (project / "src" / "run").exists()


def test_output_that_escapes_through_a_symlink_is_refused(project, tmp_path, capsys):
    outside = tmp_path / "outside"
    outside.mkdir()
    (project / "coverage").mkdir()
    os.symlink(outside, project / "coverage" / "link")

    code = run(project, "collect", "--output", "coverage/link/run")

    assert code == EXIT_INVALID
    assert "unsafe run directory" in capsys.readouterr().err
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize(
    "command", [["collect", "--baseline", "old.json"], ["report", "--run", "x", "--baseline", "b"]]
)
def test_baseline_comparison_is_refused_because_the_policy_has_no_ratchet(project, capsys, command):
    assert run(project, *command) == EXIT_INVALID
    assert "BASELINE is not supported" in capsys.readouterr().err
    assert not (project / "coverage").exists()


def test_report_regeneration_reproduces_the_report_without_rerunning_tests(project, capsys):
    _, run_dir = collect(project)
    original = (run_dir / "report.json").read_bytes()
    log_before = (run_dir / "pytest.log").read_bytes()
    (run_dir / "report.json").unlink()
    (run_dir / "functions.csv").unlink()
    capsys.readouterr()

    code = run(project, "report", "--run", "coverage/run")

    assert code == EXIT_GATE_FAILED
    assert (run_dir / "report.json").read_bytes() == original
    assert (run_dir / "functions.csv").is_file()
    assert (run_dir / "pytest.log").read_bytes() == log_before
    assert "regenerated_at" in load(run_dir / "manifest.json")
    assert "crap: outcome: GATE FAILED" in capsys.readouterr().out


def invalid_regeneration(project: Path, capsys, expected: str, run_name: str = "coverage/run"):
    capsys.readouterr()
    assert run(project, "report", "--run", run_name) == EXIT_INVALID
    assert expected in capsys.readouterr().err


def test_regeneration_rejects_source_changed_since_collection(project, capsys):
    collect(project)
    with (project / "src" / "sample.py").open("a", encoding="utf-8") as handle:
        handle.write("\n# changed after collection\n")

    invalid_regeneration(project, capsys, "no longer matches the current inputs")


def test_regeneration_rejects_changed_tests(project, capsys):
    collect(project)
    add_test(project, "test_more.py", COVER_NEVER_CALLED)

    invalid_regeneration(project, capsys, "no longer matches the current inputs")


def test_regeneration_rejects_tampered_coverage_data(project, capsys):
    _, run_dir = collect(project)
    coverage_json = run_dir / "coverage" / "coverage.json"
    coverage_json.write_text(
        coverage_json.read_text(encoding="utf-8").replace('"missing_lines"', '"missing_lines" '),
        encoding="utf-8",
    )

    invalid_regeneration(project, capsys, "no longer matches the current artifacts")


def test_regeneration_rejects_a_changed_profile(project, capsys):
    collect(project)
    profile = project / "profile.toml"
    profile.write_text(
        profile.read_text(encoding="utf-8").replace("fixture-profile", "other-profile"),
        encoding="utf-8",
    )

    invalid_regeneration(project, capsys, "no longer matches the current inputs, profile")


def test_regeneration_rejects_a_different_toolchain(project, capsys):
    _, run_dir = collect(project)
    manifest = load(run_dir / "manifest.json")
    manifest["tools"]["radon"] = "0.0.1"
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    invalid_regeneration(project, capsys, "no longer matches the current tools")


@pytest.mark.parametrize("status", ["in-progress", "invalid"])
def test_regeneration_rejects_interrupted_or_invalid_collections(project, capsys, status):
    _, run_dir = collect(project)
    manifest = load(run_dir / "manifest.json")
    manifest["status"] = status
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    invalid_regeneration(project, capsys, f"the collection is '{status}', not complete")


def test_regeneration_rejects_missing_artifacts_and_manifests(project, capsys):
    _, run_dir = collect(project)
    (run_dir / "results.json").unlink()
    invalid_regeneration(project, capsys, "run directory is incomplete")

    (run_dir / "manifest.json").unlink()
    invalid_regeneration(project, capsys, "cannot read manifest.json")


@pytest.mark.parametrize("run_name", ["coverage/absent", "src", "..", "coverage"])
def test_regeneration_rejects_runs_that_are_missing_or_outside_coverage(project, capsys, run_name):
    capsys.readouterr()
    assert run(project, "report", "--run", run_name) == EXIT_INVALID
    err = capsys.readouterr().err
    assert "does not exist" in err or "unsafe run directory" in err


def test_unreadable_profile_is_invalid(project, capsys):
    (project / "profile.toml").write_text("schema = 2\n", encoding="utf-8")

    assert run(project, "collect") == EXIT_INVALID
    assert "unsupported schema 2" in capsys.readouterr().err


def test_repository_profile_declares_the_agreed_scope():
    repository_root = Path(__file__).resolve().parents[3]
    profile = load_profile(repository_root / DEFAULT_PROFILE)

    assert profile.name == "python-coveragepy-branch-v1"
    assert profile.sources == ("scout-research/scripts/*.py",)
    assert profile.tests == ("scout-research/tests",)
