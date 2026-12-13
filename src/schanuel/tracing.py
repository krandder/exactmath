"""Trace trusted straight-line Python once into typed formula nodes."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from flint import fmpz

from ._formula import _LITERAL, Term, make
from ._runtime import CompileError, Input
from .compiler import compile
from .graph import ordered
from .real import Real, e, pi


def _constant(x: Real) -> Term:
    """Translate a captured elementary value without expanding shared children."""
    terms = {}
    operators = {"add": "+", "mul": "*", "div": "/"}
    for node in ordered(x._node):
        args = tuple(terms[a] for a in node.args)
        if node.op == "q":
            t = _term(node.data)
        elif node.op == "pi":
            t = make("constant", text="pi")
        elif node.op in operators:
            t = make(operators[node.op], args)
        elif node.op in ("pow", "root"):
            t = make("^" if node.op == "pow" else "root", (*args, _term(node.data)))
        elif node.op in ("neg", "exp", "log", "atan", "sin", "cos"):
            t = make(node.op, args)
        else:
            raise CompileError("Use an explicit alg(...) in a text formula for this constant.")
        terms[node] = t
    return terms[x._node]


def _term(x) -> Term:
    if isinstance(x, Symbol):
        if x.term.predicate:
            raise CompileError("A comparison must be the whole result or an input requirement.")
        return x.term
    if x is pi or x is e:
        return make("constant", text="pi" if x is pi else "e")
    if type(x) is int:
        return make("number", text=fmpz(x).str())
    if type(x) in (Decimal, str) and _LITERAL.fullmatch(str(x)):
        return make("number", text=str(x))
    if isinstance(x, Real):
        return _constant(x)
    if type(x) is Fraction:
        return make("/", (_term(x.numerator), _term(x.denominator)))
    raise CompileError(
        'Use exact constants in a formula, e.g. "0.1", Decimal("0.1") or Fraction(1, 10).'
    )


def _infix(op, reverse=False):
    def apply(self, other):
        left, right = _term(self), _term(other)
        if reverse:
            left, right = right, left
        if left is right and op == "*":
            return Symbol(make("^", (left, _term(2))))
        return Symbol(make(op, (left, right)))

    return apply


def _function(name):
    def call(self, *others):
        return Symbol(make(name, tuple(map(_term, (self, *others)))))

    return call


@dataclass(frozen=True, slots=True, eq=False)
class Symbol:
    term: Term

    def __bool__(self):
        raise CompileError(
            "A traced value cannot choose a Python branch. "
            "Return a comparison directly or put an input condition in require."
        )

    def __float__(self):
        raise CompileError("Use ExactMath functions such as sqrt(x) inside a compiled formula.")

    def __pos__(self):
        _term(self)
        return self

    def __neg__(self):
        return Symbol(make("neg", (_term(self),)))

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
    if not isinstance(result, Symbol) or not result.term.predicate:
        raise CompileError("Each requirement must return a comparison such as people > 0.")
    return result.term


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
            symbols = {name: Symbol(make("input", text=name)) for name in params}
            requirements = tuple(_require(c, symbols) for c in checks)
            value = fn(**symbols)

            def result(item):
                if isinstance(item, Symbol):
                    return item.term
                if params:
                    raise CompileError("Return a formula that uses at least one declared input.")
                return _term(item)

            outputs = (
                {name: result(item) for name, item in value.items()}
                if isinstance(value, Mapping)
                else result(value)
            )
            return compile(
                outputs,
                inputs={name: declared[name] for name in params},
                require=requirements,
                **options,
            )
        except CompileError:
            raise
        except (TypeError, ValueError, ArithmeticError, RecursionError) as exc:
            raise CompileError(f"Cannot trace this Python operation. {exc}") from exc

    return decorate
