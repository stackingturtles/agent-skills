import pytest
import sample


def test_covered_paths():
    assert sample.branchless(1) == 2
    assert sample.two_way(1) == "positive"
    assert sample.outer(1) == 1
    assert sample.Thing(2).doubled == 4
    assert sample.Thing.pick(3) == [1]
    assert sample.pragma_marked(1) == 1


@pytest.mark.skip(reason="fixture: must be recorded as a skipped test")
def test_skipped():
    raise AssertionError("never runs")
