"""Validation of coverage.py's JSON report before anything is scored."""

import copy
import json

import pytest
from crap_tool.errors import MeasurementError
from crap_tool.provider import load_coverage_report

VERSION = "7.18.0"


def region(executed=(), missing=(), executed_arcs=(), missing_arcs=(), start_line=1):
    return {
        "executed_lines": list(executed),
        "missing_lines": list(missing),
        "excluded_lines": [],
        "executed_branches": [list(arc) for arc in executed_arcs],
        "missing_branches": [list(arc) for arc in missing_arcs],
        "start_line": start_line,
        "summary": {
            "num_statements": len(executed) + len(missing),
            "covered_lines": len(executed),
            "num_branches": len(executed_arcs) + len(missing_arcs),
            "covered_branches": len(executed_arcs),
        },
    }


def report(functions=None):
    if functions is None:
        functions = {
            "": region(executed=[1]),
            "check": region(
                executed=[2, 3],
                missing=[4],
                executed_arcs=[(2, 3)],
                missing_arcs=[(2, 4)],
            ),
        }
    return {
        "meta": {"format": 3, "version": VERSION, "branch_coverage": True},
        "files": {"src/module.py": {"functions": functions}},
    }


def load(tmp_path, data):
    path = tmp_path / "coverage.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return load_coverage_report(path, tmp_path.resolve(), VERSION)


def test_regions_are_returned_per_resolved_source_file(tmp_path):
    files = load(tmp_path, report())
    regions = files[tmp_path.resolve() / "src" / "module.py"]
    check = regions["check"]
    assert (check.covered_branches, check.num_branches) == (1, 2)
    assert (check.covered_statements, check.num_statements) == (2, 3)
    assert check.branch_source_lines == {2}
    assert check.lines == {2, 3, 4}
    assert regions[""].num_branches == 0


@pytest.mark.parametrize(
    ("meta_change", "message"),
    [
        ({"format": 2}, "format 2 is not supported"),
        ({"version": "7.0.0"}, "written by coverage '7.0.0'"),
        ({"branch_coverage": False}, "without branch measurement"),
    ],
)
def test_incompatible_reports_are_rejected(tmp_path, meta_change, message):
    data = report()
    data["meta"].update(meta_change)
    with pytest.raises(MeasurementError, match=message):
        load(tmp_path, data)


def test_excluded_lines_are_rejected_because_the_policy_allows_no_exclusions(tmp_path):
    data = report()
    data["files"]["src/module.py"]["functions"]["check"]["excluded_lines"] = [4]
    with pytest.raises(MeasurementError, match="allows no exclusions"):
        load(tmp_path, data)


def mutate(change):
    data = report()
    change(data["files"]["src/module.py"]["functions"]["check"])
    return data


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r["summary"].update(num_branches=4), "summary counters"),
        (lambda r: r["summary"].update(covered_branches=2), "summary counters"),
        (lambda r: r["summary"].update(covered_lines=3), "summary counters"),
        (lambda r: r.update(missing_lines=[3, 4]), "summary counters|both executed and missing"),
        (lambda r: r.update(executed_lines=[2, "3"]), "not a list of integers"),
        (lambda r: r.update(executed_lines=[2, True]), "not a list of integers"),
        (lambda r: r.update(missing_branches=[[2, 4, 6]]), "malformed arc"),
        (lambda r: r.update(missing_branches="none"), "not a list of arcs"),
        (lambda r: r.update(start_line=0), "invalid start_line"),
        (lambda r: r.pop("start_line"), "unexpected structure"),
        (lambda r: r.pop("summary"), "unexpected structure"),
        (lambda r: r.update(summary=None), "unexpected structure"),
    ],
)
def test_inconsistent_or_malformed_regions_are_rejected(tmp_path, change, message):
    with pytest.raises(MeasurementError, match=message):
        load(tmp_path, mutate(change))


def test_a_line_cannot_be_both_executed_and_missing(tmp_path):
    functions = {"": region(executed=[1]), "check": region(executed=[2, 3], missing=[3])}
    with pytest.raises(MeasurementError, match="both executed and missing"):
        load(tmp_path, report(functions))


@pytest.mark.parametrize("key", ["meta", "files"])
def test_missing_top_level_sections_are_rejected(tmp_path, key):
    data = copy.deepcopy(report())
    del data[key]
    with pytest.raises(MeasurementError, match="unexpected structure"):
        load(tmp_path, data)


def test_invalid_json_and_missing_file_are_rejected(tmp_path):
    with pytest.raises(MeasurementError, match="cannot read coverage report"):
        load(tmp_path, "{not json")
    with pytest.raises(MeasurementError, match="cannot read coverage report"):
        load_coverage_report(tmp_path / "absent.json", tmp_path, VERSION)
