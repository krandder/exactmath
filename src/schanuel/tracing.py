"""Trace straight-line Python math once using the calculator's expression grammar."""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from flint import fmpz

from ._runtime import CompileError, Input
from .compiler import compile
from .graph import ordered
from .parser import _COMPARE
from .real import Real, e, pi


def _checked(text):
    # A shared Python intermediate can appear exponentially often in a tree.
    # Fail while tracing, before constructing an unbounded formula string.
    if len(text) > 1_000_000:
        raise CompileError("The expanded formula is too long. Use powers or fewer repeated terms.")
    return text


def _constant(x: Real):
    """Write a closed elementary DAG with explicit grouping, without display shortcuts."""
    formulas = {}
    operators = {"add": "+", "mul": "*", "div": "/"}
    for node in ordered(x._node):
        args = [formulas[a] for a in node.args]
        if node.op == "q":
            text = _text(node.data)
        elif node.op == "pi":
            text = "pi"
        elif node.op in operators:
            text = f"({args[0]} {operators[node.op]} {args[1]})"
        elif node.op == "neg":
            text = f"(-{args[0]})"
        elif node.op == "pow":
            text = f"({args[0]}^{fmpz(node.data).str()})"
        elif node.op == "root":
            text = f"root({args[0]}, {fmpz(node.data).str()})"
        elif node.op in ("exp", "log", "atan", "sin", "cos"):
            text = f"{node.op}({args[0]})"
        else:
            raise CompileError("Use an explicit alg(...) in a text formula for this constant.")
        formulas[node] = _checked(text)
    return formulas[x._node]


def _text(x):
    if isinstance(x, Symbol):
        if x.predicate:
            raise CompileError("A comparison must be the whole result or an input requirement.")
        return x.text
    if x is pi:
        return "pi"
    if x is e:
        return "e"
    if type(x) is int:
        return fmpz(x).str()
    if type(x) in (Decimal, str) and re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", str(x)
    ):
        return str(x)
    if isinstance(x, Real):
        return _constant(x)
    if type(x) is Fraction:
        return f"({fmpz(x.numerator).str()}/{fmpz(x.denominator).str()})"
    raise CompileError(
        'Use exact constants in a formula, e.g. "0.1", Decimal("0.1") or Fraction(1, 10).'
    )


def _group(text):
    """Keep simple comparisons readable in the saved contract and error messages."""
    if re.fullmatch(r"[a-z][a-z0-9_]*|[0-9]+(?:[.][0-9]*)?", text):
        return text
    return f"({text})"


def _infix(op, reverse=False):
    def apply(self, other):
        left, right = _text(self), _text(other)
        if reverse:
            left, right = right, left
        if self is other and op == "*":
            return Symbol(f"({left})^2")
        if self is other and op == "+":
            return Symbol(f"2*({left})")
        # A comparison is a top-level query in the shared grammar.
        return Symbol(f"{_group(left)} {op} {_group(right)}", op in _COMPARE)

    return apply


def _function(name):
    def call(self, *others):
        return Symbol(f"{name}({', '.join(map(_text, (self, *others)))})")

    return call


@dataclass(frozen=True, slots=True, eq=False)
class Symbol:
    text: str
    predicate: bool = False

    def __post_init__(self):
        _checked(self.text)

    def __bool__(self):
        raise CompileError(
            "A traced value cannot choose a Python branch. "
            "Return a comparison directly or put an input condition in require."
        )

    def __float__(self):
        raise CompileError("Use ExactMath functions such as sqrt(x) inside a compiled formula.")

    def __pos__(self):
        _text(self)
        return self

    def __neg__(self):
        return Symbol(f"-({_text(self)})")

    __add__ = _infix("+")
    __radd__ = _infix("+", True)
    __sub__ = _infix("-")
    __rsub__ = _infix("-", True)
    __mul__ = _infix("*")
    __rmul__ = _infix("*", True)
    __truediv__ = _infix("/")
    __rtruediv__ = _infix("/", True)
    __pow__ = _infix("^")
    __rpow__ = _infix("^", True)
    __eq__ = _infix("=")
    __ne__ = _infix("!=")
    __lt__ = _infix("<")
    __le__ = _infix("<=")
    __gt__ = _infix(">")
    __ge__ = _infix(">=")
    __abs__ = _function("abs")
    __round__ = _function("round")
    __floor__ = _function("floor")
    __ceil__ = _function("ceil")
    sqrt = _function("sqrt")
    root = _function("root")
    sin = _function("sin")
    cos = _function("cos")
    tan = _function("tan")
    asin = _function("asin")
    acos = _function("acos")
    atan = _function("atan")
    sinh = _function("sinh")
    cosh = _function("cosh")
    tanh = _function("tanh")
    exp = _function("exp")
    log = _function("log")


def _require(check, symbols):
    if isinstance(check, str):
        return check
    if not callable(check):
        raise CompileError("Use a comparison string or a function for each requirement.")
    names = inspect.signature(check).parameters
    if not names.keys() <= symbols.keys():
        raise CompileError("Use the declared input names in each requirement.")
    result = check(**{name: symbols[name] for name in names})
    if not isinstance(result, Symbol) or not result.predicate:
        raise CompileError("Each requirement must return a comparison such as people > 0.")
    return result.text


def function(**options):
    """Compile a straight-line Python formula at definition time.

    >>> @function(price=Input(0, 100, places=2), places=2)
    ... def with_tax(price):
    ...     return price * "1.075"
    >>> with_tax("19.99")
    '21.49'

    The decorated function runs once with symbolic inputs. Its returned
    formula becomes a Plan. Python side effects and branches are not traced.
    """
    declared = dict(options.pop("inputs", {}) or {})
    for key, value in list(options.items()):
        if type(value) is Input:
            if key in declared:
                raise CompileError(f"Declare {key} only once.")
            declared[key] = options.pop(key)
    checks = options.pop("require", ())
    if isinstance(checks, str) or callable(checks):
        checks = (checks,)
    else:
        try:
            checks = tuple(checks)
        except TypeError as exc:
            raise CompileError("Use a comparison or list of comparisons for require.") from exc

    def decorate(fn):
        params = inspect.signature(fn).parameters
        if set(params) != declared.keys() or any(
            p.kind is not inspect.Parameter.POSITIONAL_OR_KEYWORD
            or p.default is not inspect.Parameter.empty
            for p in params.values()
        ):
            raise CompileError(
                "Declare one Input for each ordinary function parameter, "
                "without defaults or variable arguments."
            )
        try:
            symbols = {name: Symbol(name) for name in params}
            requirements = tuple(_require(c, symbols) for c in checks)
            value = fn(**symbols)
            if not isinstance(value, Symbol) and params:
                raise CompileError("Return a formula that uses at least one declared input.")
            return compile(
                value.text if isinstance(value, Symbol) else _text(value),
                inputs={name: declared[name] for name in params},
                require=requirements,
                **options,
            )
        except CompileError:
            raise
        except (TypeError, ValueError, ArithmeticError, RecursionError) as exc:
            raise CompileError(f"Cannot trace this Python operation. {exc}") from exc

    return decorate
