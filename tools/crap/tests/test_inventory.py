"""Function discovery, lexical ownership and the complexity convention."""

import textwrap

import pytest
from crap_tool.errors import MeasurementError
from crap_tool.inventory import discover_functions


def discover(code: str):
    return discover_functions(textwrap.dedent(code), "example.py")


def by_name(code: str):
    return {record.identity: record for record in discover(code)}


def test_functions_methods_and_nested_functions_get_lexical_names_and_kinds():
    records = discover(
        """
        def top():
            def inner():
                def innermost():
                    return 1
                return innermost
            return inner

        class Box:
            def method(self):
                return 1

            class Nested:
                async def deep(self):
                    return 2

        def factory():
            class Local:
                def method(self):
                    return 3
            return Local
        """
    )
    assert [(r.qualname, r.kind, r.is_async) for r in records] == [
        ("top", "function", False),
        ("top.inner", "nested-function", False),
        ("top.inner.innermost", "nested-function", False),
        ("Box.method", "method", False),
        ("Box.Nested.deep", "method", True),
        ("factory", "function", False),
        ("factory.Local.method", "method", False),
    ]


def test_spans_start_on_the_def_line_not_the_decorator():
    (record,) = discover(
        """
        import functools

        @functools.cache
        def decorated(value):
            return value
        """
    )
    assert (record.start_line, record.end_line) == (5, 6)


def test_functions_defined_inside_control_flow_are_found():
    records = by_name(
        """
        import sys

        if sys.platform == "never":
            def conditional():
                return 1
        else:
            def conditional():
                if sys.argv:
                    return 2
                return 3
        """
    )
    assert set(records) == {"conditional", "conditional#2"}
    assert records["conditional"].provider_name == "conditional"
    assert records["conditional#2"].provider_name == "conditional@8"
    assert records["conditional#2"].complexity == 2


def test_property_getter_and_setter_are_distinct_functions():
    records = by_name(
        """
        class Thing:
            @property
            def value(self):
                return self._value

            @value.setter
            def value(self, new):
                if new:
                    self._value = new
        """
    )
    assert [r.complexity for r in records.values()] == [1, 2]
    assert list(records) == ["Thing.value", "Thing.value#2"]


def test_complexity_counts_decisions_in_the_function_body():
    records = by_name(
        """
        def plain():
            return 1

        def decisions(a, b):
            if a and b:
                return 1
            for item in range(3):
                if item == a:
                    return item
            return 0

        def handlers(a):
            try:
                return a
            except ValueError:
                return None

        def loops(limit):
            while limit > 10:
                limit -= 1
            return [item for item in range(limit) if item % 2]
        """
    )
    assert {name: r.complexity for name, r in records.items()} == {
        "plain": 1,
        "decisions": 5,
        "handlers": 2,
        "loops": 4,
    }


def test_nested_function_decisions_are_not_counted_in_the_enclosing_function():
    records = by_name(
        """
        def outer(flag):
            def inner(value):
                if value:
                    return 1
                if flag:
                    return 2
                return 3
            return inner
        """
    )
    assert records["outer"].complexity == 1
    assert records["outer.inner"].complexity == 3


def test_lambdas_and_conditional_expressions_belong_to_the_enclosing_function():
    records = by_name(
        """
        def owner(flag):
            chooser = lambda value: value or flag
            return chooser(1) if flag else 0
        """
    )
    assert list(records) == ["owner"]
    assert records["owner"].complexity == 3


def test_module_without_functions_has_an_empty_inventory():
    assert discover("VALUE = 1 if True else 2\n") == []


def test_function_body_on_the_def_line_is_an_explicit_unsupported_construct():
    with pytest.raises(MeasurementError, match=r"unsupported construct.*`def` line"):
        discover("def oneliner(value): return 1 if value else 2\n")


def test_unparseable_source_is_rejected():
    with pytest.raises(MeasurementError, match=r"example\.py: cannot parse source"):
        discover("def broken(:\n")
