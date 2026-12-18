"""Safe evaluator for decision rules written in process definitions.

Process authors write rules such as ``severity == 'major' or amount > 50000``.
Running those with ``eval`` would let a process file execute arbitrary code, so
rules are parsed into an AST and only a small whitelist of node types is
allowed: comparisons, boolean logic, arithmetic, names and literals.
"""
from __future__ import annotations

import ast
import operator
from typing import Any, Mapping

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


class RuleError(ValueError):
    """Raised when a rule uses syntax outside the allowed subset."""


def names_in(rule: str) -> set[str]:
    """Return every variable name a rule reads. Used by the compiler to
    check that a decision only depends on data collected earlier."""
    tree = ast.parse(rule, mode="eval")
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in {"None", "True", "False"}}


def evaluate(rule: str, context: Mapping[str, Any]) -> Any:
    tree = ast.parse(rule, mode="eval")
    return _eval(tree.body, context)


def _eval(node: ast.AST, ctx: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in ctx:
            raise RuleError(f"unknown variable '{node.id}'")
        return ctx[node.id]
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e, ctx) for e in node.elts]
    if isinstance(node, ast.BoolOp):
        values = (_eval(v, ctx) for v in node.values)
        return all(values) if isinstance(node.op, ast.And) else any(values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not _eval(node.operand, ctx)
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval(node.left, ctx), _eval(node.right, ctx))
    if isinstance(node, ast.Compare):
        left = _eval(node.left, ctx)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval(comparator, ctx)
            if type(op) not in _CMP_OPS or not _CMP_OPS[type(op)](left, right):
                return False
            left = right
        return True
    raise RuleError(f"unsupported syntax: {type(node).__name__}")
