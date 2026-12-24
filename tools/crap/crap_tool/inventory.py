"""Function inventory and cyclomatic complexity, independent of test execution.

Convention `radon-cc-own-v1`: every `def` and `async def` is one function,
wherever it is nested. Its complexity is radon's cyclomatic complexity for its
own body, not counting nested `def`s (those are functions of their own).
Lambdas and comprehensions belong to the enclosing function.
"""

import ast
from dataclasses import dataclass

from radon.visitors import ComplexityVisitor

from .errors import MeasurementError

_FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class FunctionRecord:
    qualname: str
    kind: str  # "function", "method" or "nested-function"
    is_async: bool
    start_line: int  # the line holding `def`
    end_line: int
    complexity: int
    ordinal: int  # 1 for the first definition of this qualname in the file

    @property
    def provider_name(self) -> str:
        """The name coverage.py gives this function's region."""
        return self.qualname if self.ordinal == 1 else f"{self.qualname}@{self.start_line}"

    @property
    def identity(self) -> str:
        """Name that survives line insertions; repeats get a `#n` suffix."""
        return self.qualname if self.ordinal == 1 else f"{self.qualname}#{self.ordinal}"


def _own_complexity(node: _FunctionNode, where: str) -> int:
    visitor = ComplexityVisitor()
    visitor.visit(node)
    if len(visitor.functions) != 1:
        raise MeasurementError(f"{where}: radon did not return one complexity record")
    complexity = visitor.functions[0].complexity
    if type(complexity) is not int or complexity < 1:
        raise MeasurementError(f"{where}: radon returned invalid complexity {complexity!r}")
    return complexity


def _collect(
    node: ast.AST, scope: tuple[str, ...], kind: str, found: list[tuple[_FunctionNode, str, str]]
) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            found.append((child, ".".join((*scope, child.name)), kind))
            _collect(child, (*scope, child.name), "nested-function", found)
        elif isinstance(child, ast.ClassDef):
            _collect(child, (*scope, child.name), "method", found)
        else:
            _collect(child, scope, kind, found)


def discover_functions(source: str, filename: str) -> list[FunctionRecord]:
    """Return every function in `source`, in source order."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        raise MeasurementError(f"{filename}: cannot parse source: {exc.msg}") from exc

    found: list[tuple[_FunctionNode, str, str]] = []
    _collect(tree, (), "function", found)
    found.sort(key=lambda item: item[0].lineno)

    seen: dict[str, int] = {}
    records = []
    for node, qualname, kind in found:
        where = f"{filename}:{node.lineno} ({qualname})"
        if node.body[0].lineno == node.lineno:
            raise MeasurementError(
                f"{where}: unsupported construct: the function body starts on the `def` line, "
                "so coverage cannot be attributed to it; put the body on its own line"
            )
        seen[qualname] = seen.get(qualname, 0) + 1
        records.append(
            FunctionRecord(
                qualname=qualname,
                kind=kind,
                is_async=isinstance(node, ast.AsyncFunctionDef),
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                complexity=_own_complexity(node, where),
                ordinal=seen[qualname],
            )
        )
    return records
