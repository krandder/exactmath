"""Eliminate one closed real coefficient without changing any output decision."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from ._formula import Term
from ._runtime import CompileError
from .parser import _COMPARE, as_real
from .real import Real


class NeedsCover(Exception):
    """The expression needs interval subdivision or singleton evaluation."""


def representative(c: Real, denominator: int, max_bits: int) -> Fraction:
    """Preserve the order of c against every rational of denominator <= D.

    A dyadic cell of width < 1/D² contains at most one such reduced
    rational. The closest candidate to its center is necessarily that
    rational if it exists. One certified comparison handles exact ties.
    """
    if c.rational is not None:
        return c.rational
    ball = c.enclose(64)
    if any(t.mantissa and t.order() > max_bits for t in (ball.lower, ball.upper)):
        raise CompileError("This coefficient is too large. Increase max_bits.")
    scale = 1 << (2 * denominator.bit_length() + 1)
    k = math.floor(c * scale)
    lo, hi = Fraction(k, scale), Fraction(k + 1, scale)
    middle = Fraction(2 * k + 1, 2 * scale)
    candidate = middle.limit_denominator(denominator)
    if not lo <= candidate <= hi:
        return middle
    sign = (c - candidate).sign()
    return candidate if sign == 0 else lo if sign < 0 else hi


@dataclass(frozen=True, slots=True)
class Linear:
    """The value of registers a and b combined as a*c + b."""

    a: int
    b: int
    c: Real


def _linear(circuit, term: Term) -> Linear:
    """Called only when exact rational lowering failed."""
    op, args = term.op, term.args
    if term.closed:
        return Linear(
            circuit.constant(Fraction(1)), circuit.constant(Fraction(0)), as_real(term.evaluate({}))
        )
    if op == "neg":
        x = _linear(circuit, args[0])
        return Linear(circuit.negate(x.a), circuit.negate(x.b), x.c)
    if op not in ("+", "-", "*", "/"):
        raise NeedsCover
    try:
        number = circuit.lower(args[0])
    except NeedsCover:
        number = circuit.lower(args[1])
        x = _linear(circuit, args[0])
        if op in ("+", "-"):
            return Linear(x.a, circuit.binary(op, x.b, number), x.c)
        return Linear(
            circuit.binary(op, x.a, number, args[1]),
            circuit.binary(op, x.b, number, args[1]),
            x.c,
        )
    if op == "/":
        if not args[1].closed:
            raise NeedsCover
        return Linear(number, circuit.constant(Fraction(0)), 1 / as_real(args[1].evaluate({})))
    x = _linear(circuit, args[1])
    if op == "+":
        return Linear(x.a, circuit.binary("+", number, x.b), x.c)
    if op == "-":
        return Linear(circuit.negate(x.a), circuit.binary("-", number, x.b), x.c)
    return Linear(circuit.binary("*", number, x.a), circuit.binary("*", number, x.b), x.c)


def _monotone(circuit, term):
    """Reduce comparisons between exp/log of rationals and constants to a cut."""
    left, right = term.args
    if (
        left.op == right.op
        and left.op in ("exp", "sqrt", "log", "ln")
        and len(left.args) == len(right.args) == 1
    ):
        a, b = circuit.lower(left.args[0]), circuit.lower(right.args[0])
        if left.op == "sqrt" and not {a, b} <= circuit.nonnegative:
            raise CompileError("Both square roots need nonnegative inputs.")
        if left.op in ("log", "ln"):
            circuit.positive(a, left.args[0])
            circuit.positive(b, right.args[0])
        return circuit.binary(term.op, a, b)
    reverse = left.closed
    if reverse:
        left, right = right, left
    if not right.closed or left.op not in ("exp", "log", "ln") or len(left.args) != 1:
        raise NeedsCover
    reg = circuit.lower(left.args[0])
    y = as_real(right.evaluate({}))
    if left.op == "exp":
        if y.sign() <= 0:
            return circuit.constant(Fraction(_COMPARE[term.op](-1 if reverse else 1, 0)))
        threshold = y.log()
    else:
        circuit.positive(reg, left.args[0])
        threshold = y.exp()
    cut = representative(threshold, circuit.facts[reg].d, circuit.max_bits)
    other = circuit.constant(cut)
    return circuit.binary(term.op, other, reg) if reverse else circuit.binary(term.op, reg, other)


def reduce_output(circuit, term: Term, output):
    """Compile a decision, never return a surrogate as an exact real value."""
    if term.closed or output.kind == "fraction":
        raise NeedsCover
    if output.kind == "boolean":
        try:
            return _monotone(circuit, term)
        except NeedsCover:
            pass
        root = Term("-", term.args)
        quantum = 1
    else:
        root = term
        if output.kind == "fixed":
            quantum = 2 * 10**output.places
        else:
            # All binary32/64 values and halfway boundaries lie on this grid.
            quantum = 1 << (150 if output.kind == "f32" else 1075)
    expr = _linear(circuit, root)
    a, b = circuit.facts[expr.a], circuit.facts[expr.b]
    # For a=n/d, b=m/e, the target a*c+b=k/Q means
    # c=(k*e-Q*m)*d/(Q*e*n). A zero coefficient makes c irrelevant.
    limit = max(1, quantum * b.d * a.n)
    cut = representative(expr.c, limit, circuit.max_bits)
    result = circuit.binary("*", expr.a, circuit.constant(cut))
    result = circuit.binary("+", result, expr.b)
    if output.kind == "boolean":
        result = circuit.binary(term.op, result, circuit.constant(Fraction(0)))
    return result
