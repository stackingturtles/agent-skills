"""Joining functions to coverage regions, the declared fallback, and the report."""

import textwrap
from fractions import Fraction

import pytest
from crap_tool.errors import MeasurementError
from crap_tool.measure import POLICY, build_report, measure_file
from crap_tool.provider import Region

SOURCE = textwrap.dedent(
    """\
    import sys


    def check(value):
        if value:
            return 1
        return 2


    def plain():
        return sys.argv
    """
)


def region(name, start_line, executed=(), missing=(), covered=0, branches=0, sources=()):
    return Region(
        name=name,
        start_line=start_line,
        executed_lines=frozenset(executed),
        missing_lines=frozenset(missing),
        covered_branches=covered,
        num_branches=branches,
        branch_source_lines=frozenset(sources),
    )


def regions(**overrides):
    base = {
        "": region("", 1, executed=[1, 4, 10]),
        "check": region(
            "check", 4, executed=[5, 6], missing=[7], covered=1, branches=2, sources=[5]
        ),
        "plain": region("plain", 10, missing=[11]),
    }
    base.update(overrides)
    return {name: value for name, value in base.items() if value is not None}


def measure(found=None):
    return measure_file("pkg/mod.py", SOURCE, regions() if found is None else found)


def test_branch_counts_of_the_function_region_drive_the_score():
    measurements, _ = measure()
    check = measurements[0]
    assert check.identity == "pkg/mod.py::check"
    assert (check.coverage_basis, check.covered, check.total) == ("branch", 1, 2)
    assert check.crap == Fraction(5, 2)
    assert check.passes


def test_function_without_branch_outcomes_uses_the_declared_statement_fallback():
    measurements, _ = measure()
    plain = measurements[1]
    assert (plain.coverage_basis, plain.covered, plain.total) == ("statement-fallback", 0, 1)
    assert plain.crap == Fraction(2)  # C=1, uncovered: 1 + 1


def test_branch_basis_ignores_statement_counts_when_branches_exist():
    found = regions(
        check=region("check", 4, executed=[5, 6, 7], covered=0, branches=2, sources=[5])
    )
    measurements, _ = measure(found)
    assert (measurements[0].coverage_basis, measurements[0].covered) == ("branch", 0)


def test_module_level_code_is_reported_as_unscored_not_dropped():
    _, module_level = measure()
    assert module_level == {
        "path": "pkg/mod.py",
        "kind": "module-level",
        "reason": "code outside every function is not a function and is not scored",
        "statements": 3,
        "covered_statements": 3,
        "branches": 0,
        "covered_branches": 0,
    }


@pytest.mark.parametrize(
    ("found", "message"),
    [
        (regions(plain=None), r"pkg/mod\.py:10 \(plain\): no coverage region"),
        (regions(**{"": None}), "no module-level region"),
        (
            regions(ghost=region("ghost", 20, missing=[21])),
            r"regions without a matching function: \['ghost'\]",
        ),
        (regions(plain=region("plain", 9, missing=[11])), "ambiguous mapping"),
        (regions(plain=region("plain", 10, missing=[12])), "lines outside the function"),
        (regions(plain=region("plain", 10, missing=[10])), "more than one region"),
        (
            regions(plain=region("plain", 10, missing=[11], branches=2, sources=[5])),
            "lines outside the function",
        ),
        (regions(plain=region("plain", 10, missing=[7])), "more than one region"),
        (regions(plain=region("plain", 10)), "no measurable statements"),
    ],
)
def test_missing_or_ambiguous_mappings_invalidate_the_measurement(found, message):
    with pytest.raises(MeasurementError, match=message):
        measure(found)


def report_for(measurements):
    return build_report(
        {"name": "p", "component": "c", "language": "python", "sources": [], "tests": []},
        {"radon": "6.0.1"},
        {"total": 1, "passed": 1, "skipped": 0, "skipped_ids": []},
        measurements,
        [{"path": "pkg/mod.py"}],
    )


def test_report_lists_full_precision_scores_in_deterministic_order():
    measurements, _ = measure()
    forwards = report_for(measurements)
    assert report_for(list(reversed(measurements))) == forwards
    assert [f["id"] for f in forwards["functions"]] == ["pkg/mod.py::check", "pkg/mod.py::plain"]
    check = forwards["functions"][0]
    assert check["crap"] == 2.5
    assert check["crap_exact"] == "5/2"
    assert check["coverage"] == 0.5
    assert (check["start_line"], check["end_line"], check["complexity"]) == (4, 7, 2)
    assert (
        forwards["policy"]
        == POLICY
        == {
            "threshold": 30,
            "rule": "every function must score strictly below the threshold, unrounded",
            "exclusions": [],
            "ratchet": False,
        }
    )
    assert forwards["profile"]["coverage_basis"] == "branch"
    assert forwards["profile"]["complexity"] == "radon-cc-own-v1"
    assert forwards["rollup"] == {
        "function_count": 2,
        "failing_count": 0,
        "failing_ids": [],
        "max_crap": 2.5,
        "max_crap_id": "pkg/mod.py::check",
    }
    assert forwards["outcome"] == "pass"


def test_one_function_at_thirty_fails_the_whole_report():
    source = "def risky(a, b, c, d):\n    return a and b and c and d or a\n"
    found = {"": region("", 1, executed=[1]), "risky": region("risky", 1, missing=[2])}
    measurements, _ = measure_file("pkg/risky.py", source, found)
    assert measurements[0].record.complexity == 5
    assert measurements[0].crap == 30
    report = report_for(measurements)
    assert report["outcome"] == "gate-failed"
    assert report["rollup"]["failing_ids"] == ["pkg/risky.py::risky"]
    assert report["functions"][0]["passes"] is False


def test_empty_scope_and_duplicate_identities_are_rejected():
    with pytest.raises(MeasurementError, match="contains no functions"):
        report_for([])
    measurements, _ = measure()
    with pytest.raises(MeasurementError, match="identities are not unique"):
        report_for([measurements[0], measurements[0]])
