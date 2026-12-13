"""Eliminate one closed real coefficient without changing any output decision."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from ._formula import Term, make
from ._runtime import CompileError
from .parser import _COMPARE, as_real
from .real import Real, pi
from .rounding import BINARY32, BINARY64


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
        raise CompileError(
            "This coefficient is too large. Increase max_bits.", code="budget", setting="max_bits"
        )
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
    b: int | None  # None represents an absent additive term.
    c: Real


def _combine(circuit, op, left, right):
    if right is None:
        return left
    if left is None:
        return circuit.negate(right) if op == "-" else right
    return circuit.binary(op, left, right)


def _linear(circuit, term: Term) -> Linear:
    if circuit.legacy:
        return _collect(circuit, term)
    if term not in circuit.linear:
        circuit.linear[term] = _collect(circuit, term)
    return circuit.linear[term]


def _collect(circuit, term: Term) -> Linear:
    """Distribute rational factors and collect uses of the same real coefficient."""
    op, args = term.op, term.args
    if term.closed:
        return Linear(circuit.constant(Fraction(1)), None, as_real(term.evaluate({})))
    if op == "neg":
        x = _linear(circuit, args[0])
        return Linear(circuit.negate(x.a), _combine(circuit, "-", None, x.b), x.c)
    if op not in ("+", "-", "*", "/"):
        raise NeedsCover
    try:
        number = circuit.lower(args[0])
    except NeedsCover:
        try:
            number = circuit.lower(args[1])
        except NeedsCover:
            if op not in ("+", "-"):
                raise
            x, y = (_linear(circuit, arg) for arg in args)
            if x.c._node is not y.c._node:
                raise NeedsCover from None
            return Linear(circuit.binary(op, x.a, y.a), _combine(circuit, op, x.b, y.b), x.c)
        if op == "*" and args[0].closed:
            return Linear(number, None, as_real(args[0].evaluate({})))
        x = _linear(circuit, args[0])
        if op in ("+", "-"):
            return Linear(x.a, _combine(circuit, op, x.b, number), x.c)
        # Lowering the multiplier always checks the divisor, even if a is zero.
        return Linear(
            circuit.binary(op, x.a, number, args[1]),
            None if x.b is None else circuit.binary(op, x.b, number, args[1]),
            x.c,
        )
    if op == "/":
        if not args[1].closed:
            raise NeedsCover
        return Linear(number, None, 1 / as_real(args[1].evaluate({})))
    if op == "*" and args[1].closed:
        return Linear(number, None, as_real(args[1].evaluate({})))
    x = _linear(circuit, args[1])
    if op in ("+", "-"):
        a = circuit.negate(x.a) if op == "-" else x.a
        return Linear(a, _combine(circuit, op, number, x.b), x.c)
    return Linear(
        circuit.binary("*", number, x.a),
        None if x.b is None else circuit.binary("*", number, x.b),
        x.c,
    )


def _monotone(circuit, term):
    """Reduce comparisons to an exact rational threshold or a squared distance."""
    left, right = term.args
    if left.op in ("sqrt", "hypot") or right.op in ("sqrt", "hypot"):
        try:
            return circuit.radical_comparison(term)
        except NeedsCover:
            pass
    if (
        left.op == right.op
        and left.op in ("exp", "log", "ln", "atan")
        and len(left.args) == len(right.args) == 1
    ):
        try:
            a, b = circuit.lower(left.args[0]), circuit.lower(right.args[0])
        except NeedsCover:
            pass
        else:
            if left.op in ("log", "ln"):
                circuit.positive(a, left.args[0])
                circuit.positive(b, right.args[0])
            return circuit.binary(term.op, a, b)
    reverse = left.closed
    if reverse:
        left, right = right, left
    if not right.closed:
        raise NeedsCover

    def constant_order(order):
        return circuit.constant(Fraction(_COMPARE[term.op](-order if reverse else order, 0)))

    if left.op in ("sqrt", "hypot"):
        reg = circuit.radicand(left)
        y = as_real(right.evaluate({}))
        if y.sign() < 0:
            return constant_order(1)
        threshold = y**2
    elif left.op in ("exp", "log", "ln", "atan") and len(left.args) == 1:
        reg = circuit.lower(left.args[0])
        y = as_real(right.evaluate({}))
        if left.op == "exp":
            if y.sign() <= 0:
                return constant_order(1)
            threshold = y.log()
        elif left.op == "atan":
            if y >= pi / 2:
                return constant_order(-1)
            if y <= -pi / 2:
                return constant_order(1)
            threshold = y.tan()
        else:
            circuit.positive(reg, left.args[0])
            threshold = y.exp()
    else:
        raise NeedsCover
    cut = representative(threshold, circuit.facts[reg].d, circuit.max_bits)
    other = circuit.constant(cut)
    return circuit.binary(term.op, other, reg) if reverse else circuit.binary(term.op, reg, other)


def _binary_quantum(expr, denominator, kind):
    """Choose a lattice containing every reachable IEEE rounding boundary."""
    fmt = BINARY32 if kind == "f32" else BINARY64
    lower = fmt.emin
    if expr.b is None:
        # Without an offset, a nonzero a*c is at least |c|/D in magnitude.
        # Include the power-of-two lower bound itself on the lattice so the
        # surrogate cannot cross into a finer binade. Zero stays on the grid.
        ball = expr.c.enclose(64)
        if ball.sign in (1, -1):
            order = min(t.order() for t in (ball.lower, ball.upper))
            lower = max(lower, min(fmt.emax, order - (denominator - 1).bit_length()))
    return 1 << max(0, fmt.fraction + 1 - lower)


def reduce_output(circuit, term: Term, output):
    """Compile a decision, never return a surrogate as an exact real value."""
    if term.closed or output.kind == "fraction":
        raise NeedsCover
    if output.kind == "boolean":
        try:
            return _monotone(circuit, term)
        except NeedsCover:
            pass
        root = make("-", term.args)
        quantum = 1
    else:
        root = term
        if output.kind == "fixed":
            quantum = 2 * 10**output.places
    expr = _linear(circuit, root)
    a = circuit.facts[expr.a]
    if output.kind in ("f32", "f64"):
        quantum = _binary_quantum(expr, a.d, output.kind)
    denominator = 1 if expr.b is None else circuit.facts[expr.b].d
    # For a=n/d, b=m/e, the target a*c+b=k/Q means
    # c=(k*e-Q*m)*d/(Q*e*n). A zero coefficient makes c irrelevant.
    limit = max(1, quantum * denominator * a.n)
    cut = representative(expr.c, limit, circuit.max_bits)
    result = circuit.binary("*", expr.a, circuit.constant(cut))
    result = _combine(circuit, "+", result, expr.b)
    if output.kind == "boolean":
        result = circuit.binary(term.op, result, circuit.constant(Fraction(0)))
    return result
