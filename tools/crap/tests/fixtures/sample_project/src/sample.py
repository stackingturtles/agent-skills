"""Fixture module measured by the CRAP collector's own tests.

Each function has a known complexity and a known coverage under
`tests/test_sample.py`; the expected scores are asserted in
`tools/crap/tests/test_collect.py`. Do not tidy this file.
"""


def branchless(value):
    return value + 1


def two_way(value):
    if value > 0:
        return "positive"
    return "non-positive"


def never_called(first, second):
    if first and second:
        return 1
    for index in range(3):
        if index == first:
            return index
    return 0


def outer(flag):
    def inner(value):
        if value:
            return 1
        return 2

    return inner(flag) if flag is not None else 0


def uncovered_boolean(first, second, third):
    return (first and second) or third


class Thing:
    def __init__(self, value):
        self.value = value

    @property
    def doubled(self):
        return self.value * 2

    @doubled.setter
    def doubled(self, value):
        if value:
            self.value = value // 2

    @staticmethod
    def pick(limit):
        while limit > 10:
            limit -= 1
        return [item for item in range(limit) if item % 2]

    async def later(self, value):
        try:
            return value
        except ValueError:
            return None


def pragma_marked(value):  # pragma: no cover
    if value:  # pragma: no branch
        return 1
    return 2
