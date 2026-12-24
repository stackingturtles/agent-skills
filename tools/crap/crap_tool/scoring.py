"""The CRAP formula and this project's strict gate.

Scores are exact rationals, so classification never depends on rounding.
"""

from fractions import Fraction

# A function passes only when its unrounded score is strictly below this.
THRESHOLD = 30


def _require_int(value: object, name: str, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}, got {value!r}")
    return value


def crap_score(complexity: int, covered: int, total: int) -> Fraction:
    """Return C^2 * (1 - covered/total)^3 + C as an exact fraction."""
    complexity = _require_int(complexity, "complexity", 1)
    total = _require_int(total, "total", 1)
    covered = _require_int(covered, "covered", 0)
    if covered > total:
        raise ValueError(f"covered ({covered}) exceeds total ({total})")
    uncovered = Fraction(total - covered, total)
    return complexity**2 * uncovered**3 + complexity


def passes_gate(score: Fraction) -> bool:
    """Strict policy: exactly 30 fails."""
    return score < THRESHOLD
