"""The CRAP formula and the strict below-30 gate."""

from fractions import Fraction

import pytest
from crap_tool.scoring import THRESHOLD, crap_score, passes_gate


@pytest.mark.parametrize(
    ("complexity", "covered", "total", "expected"),
    [
        (1, 1, 1, Fraction(1)),  # full coverage: the score is the complexity
        (5, 0, 4, Fraction(30)),  # zero coverage: C^2 + C
        (6, 0, 4, Fraction(42)),
        (10, 0, 1, Fraction(110)),
        (10, 1, 2, Fraction(45, 2)),  # 22.5
        (30, 7, 7, Fraction(30)),
        (40, 3, 3, Fraction(40)),
    ],
)
def test_score_matches_the_formula(complexity, covered, total, expected):
    assert crap_score(complexity, covered, total) == expected


def test_threshold_is_thirty():
    assert THRESHOLD == 30


@pytest.mark.parametrize(("complexity", "covered", "total"), [(5, 0, 1), (30, 1, 1)])
def test_exactly_thirty_fails_the_gate(complexity, covered, total):
    score = crap_score(complexity, covered, total)
    assert score == 30
    assert not passes_gate(score)


def test_a_score_that_rounds_to_thirty_but_is_below_it_passes():
    score = crap_score(5, 1, 100_000)
    assert f"{float(score):.2f}" == "30.00"
    assert score < 30
    assert passes_gate(score)


def test_a_score_just_above_thirty_fails_even_when_it_displays_as_thirty():
    score = Fraction(30) + Fraction(1, 10**9)
    assert f"{float(score):.2f}" == "30.00"
    assert not passes_gate(score)


def test_scores_above_thirty_fail_and_full_coverage_cannot_rescue_high_complexity():
    assert not passes_gate(crap_score(6, 0, 1))
    assert not passes_gate(crap_score(40, 9, 9))
    assert passes_gate(crap_score(29, 9, 9))


@pytest.mark.parametrize(
    ("complexity", "covered", "total"),
    [
        (0, 0, 1),  # complexity is at least 1
        (-1, 0, 1),
        (True, 0, 1),
        (2.0, 0, 1),
        (2, -1, 1),
        (2, 2, 1),  # more covered than exists
        (2, 0, 0),  # no denominator: coverage is undefined, never assumed
        (2, 0.5, 1),
        (2, 0, float("nan")),
        (2, None, 1),
    ],
)
def test_invalid_numeric_input_is_rejected(complexity, covered, total):
    with pytest.raises(ValueError, match=r"must be an integer|exceeds"):
        crap_score(complexity, covered, total)
