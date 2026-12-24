"""Fixture module that no test imports; its function must still be scored."""


def lonely(value):
    if value:
        return 1
    return 2
