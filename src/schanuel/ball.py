"""Closed dyadic intervals, with outward arithmetic provided by FLINT/Arb."""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from threading import RLock

from flint import arb, ctx, fmpq, fmpz

# python-flint exposes one ambient precision. Include restoration in the lock.
_lock = RLock()


@contextmanager
def workprec(bits: int) -> Iterator[None]:
    if not isinstance(bits, int) or bits < 2:
        raise ValueError("working precision must be an integer of at least 2 bits")
    with _lock, ctx.workprec(bits):
        yield


class Indeterminate(ArithmeticError):
    """The input enclosure is too wide to evaluate a partial operation."""


Scalar = int | str | Fraction | Decimal


def rational(value: Scalar) -> Fraction:
    if isinstance(value, float):
        raise TypeError(
            'use Real("0.1") for an exact decimal or Real.from_float(x) for the binary value'
        )
    if isinstance(value, Decimal) and not value.is_finite():
        raise ValueError("expected a finite decimal")
    if not isinstance(value, (int, str, Fraction, Decimal)):
        raise TypeError("expected an integer, Fraction, Decimal or rational/decimal string")
    if not isinstance(value, str):
        return Fraction(value)
    text = value.strip()
    # GMP handles arbitrarily long decimal mantissas without disabling the
    # interpreter's process-wide guard for base-ten integer conversions.
    if re.fullmatch(r"[+-]?[0-9]+/[0-9]+", text):
        a, b = text.removeprefix("+").split("/")
        return Fraction(int(fmpz(a)), int(fmpz(b)))
    n, k = decimal_parts(text)
    return Fraction(n * 10**k) if k >= 0 else Fraction(n, 10 ** (-k))


def decimal_parts(text: str) -> tuple[int, int]:
    """Exact signed integer and decimal scale, without expanding the power."""
    match = re.fullmatch(r"([+-]?)((?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+))(?:[eE]([+-]?[0-9]+))?", text)
    if not match:
        raise ValueError("invalid rational or decimal literal")
    sign, mantissa, power = match.groups()
    whole, _, tail = mantissa.partition(".")
    n = int(fmpz(whole + tail))
    if not n:
        return 0, 0
    if sign == "-":
        n = -n
    k = int(fmpz((power or "0").removeprefix("+"))) - len(tail)
    return n, k


def _arb(q: Fraction) -> arb:
    return arb(fmpq(q.numerator, q.denominator))


@dataclass(frozen=True, slots=True)
class Dyadic:
    """The number mantissa times 2**exponent, with no binary64 conversion."""

    mantissa: int
    exponent: int

    def __post_init__(self) -> None:
        if not isinstance(self.mantissa, int) or not isinstance(self.exponent, int):
            raise TypeError("dyadic coordinates must be integers")

    @classmethod
    def _exact(cls, x: arb) -> Dyadic:
        m, e = x.man_exp()
        return cls(int(m), int(e))

    def _point(self) -> arb:
        return arb((self.mantissa, self.exponent))

    @property
    def fraction(self) -> Fraction:
        """Materialize the value. This takes space proportional to |exponent|."""
        if self.exponent >= 0:
            return Fraction(self.mantissa << self.exponent)
        return Fraction(self.mantissa, 1 << -self.exponent)

    def order(self) -> int:
        """Return floor(log2(abs(self))) for a nonzero endpoint."""
        if not self.mantissa:
            raise ValueError("zero has no binary order")
        return abs(self.mantissa).bit_length() - 1 + self.exponent


@dataclass(frozen=True, slots=True)
class Ball:
    """A closed finite interval with dyadic endpoints.

    Use Ball.point, Ball.interval or Ball.pi. Arithmetic uses the greater
    working precision of its inputs. Increasing precision cannot recover
    information already lost in an input interval. Re-evaluate an expression
    to obtain tighter bounds.
    """

    lower: Dyadic
    upper: Dyadic
    bits: int

    def __post_init__(self) -> None:
        with workprec(self.bits):
            if self.lower._point() > self.upper._point():
                raise ValueError("reversed interval")

    @classmethod
    def _from_arb(cls, x: arb, bits: int) -> Ball:
        return cls._outward(x, x, bits)

    @classmethod
    def _outward(cls, lo: arb, hi: arb, bits: int) -> Ball:
        with workprec(bits):
            if not lo.is_finite() or not hi.is_finite():
                raise Indeterminate("operation did not yield a finite enclosure")
            return cls(Dyadic._exact(lo.lower()), Dyadic._exact(hi.upper()), bits)

    @classmethod
    def point(cls, x: Scalar, bits: int = 128) -> Ball:
        with workprec(bits):
            return cls._from_arb(_arb(rational(x)), bits)

    @classmethod
    def interval(cls, lo: Scalar, hi: Scalar, bits: int = 128) -> Ball:
        left, right = rational(lo), rational(hi)
        if left > right:
            raise ValueError("reversed interval")
        with workprec(bits):
            return cls._outward(_arb(left), _arb(right), bits)

    @classmethod
    def pi(cls, bits: int = 128) -> Ball:
        with workprec(bits):
            return cls._from_arb(arb.pi(), bits)

    @property
    def lo(self) -> Fraction:
        return self.lower.fraction

    @property
    def hi(self) -> Fraction:
        return self.upper.fraction

    @property
    def width(self) -> Fraction:
        return self.hi - self.lo

    def contains(self, x: Scalar) -> bool:
        return self.lo <= rational(x) <= self.hi

    @property
    def sign(self) -> int | None:
        if self.lower.mantissa > 0:
            return 1
        if self.upper.mantissa < 0:
            return -1
        if self.lower.mantissa == self.upper.mantissa == 0:
            return 0
        return None

    def _coerce(self, other: Ball | Scalar) -> Ball:
        return other if isinstance(other, Ball) else Ball.point(other, self.bits)

    def _binary(self, other: Ball | Scalar, op: Callable) -> Ball:
        rhs = self._coerce(other)
        bits = max(self.bits, rhs.bits)
        with workprec(bits):
            # On a rectangle free of poles these operations attain extrema
            # at corners. Compare the directed bounds, never the midpoints.
            corners = [
                op(x._point(), y._point())
                for x in (self.lower, self.upper)
                for y in (rhs.lower, rhs.upper)
            ]
            if not all(c.is_finite() for c in corners):
                raise Indeterminate("nonfinite interval corner")
            lo = min(c.lower() for c in corners)
            hi = max(c.upper() for c in corners)
            return Ball._outward(lo, hi, bits)

    def __neg__(self) -> Ball:
        with workprec(self.bits):
            return Ball._outward(-self.upper._point(), -self.lower._point(), self.bits)

    def __add__(self, other: Ball | Scalar) -> Ball:
        return self._binary(other, operator.add)

    __radd__ = __add__

    def __sub__(self, other: Ball | Scalar) -> Ball:
        return self._binary(other, operator.sub)

    def __rsub__(self, other: Scalar) -> Ball:
        return self._coerce(other) - self

    def __mul__(self, other: Ball | Scalar) -> Ball:
        return self._binary(other, operator.mul)

    __rmul__ = __mul__

    def __truediv__(self, other: Ball | Scalar) -> Ball:
        rhs = self._coerce(other)
        if rhs.sign in (None, 0):
            raise Indeterminate("denominator interval contains zero")
        return self._binary(rhs, operator.truediv)

    def __rtruediv__(self, other: Scalar) -> Ball:
        return self._coerce(other) / self

    def _increasing(self, op: Callable[[arb], arb]) -> Ball:
        with workprec(self.bits):
            return Ball._outward(op(self.lower._point()), op(self.upper._point()), self.bits)

    def sqrt(self) -> Ball:
        if self.lower.mantissa < 0:
            raise Indeterminate("square root requires a nonnegative interval")
        return self._increasing(arb.sqrt)

    def exp(self) -> Ball:
        return self._increasing(arb.exp)

    def log(self) -> Ball:
        if self.lower.mantissa <= 0:
            raise Indeterminate("log requires a positive interval")
        return self._increasing(arb.log)

    def atan(self) -> Ball:
        return self._increasing(arb.atan)

    def _trig(self, op: Callable[[arb], arb]) -> Ball:
        with workprec(self.bits):
            # The complete hull is essential if an extremum lies inside.
            hull = self.lower._point().union(self.upper._point())
            return Ball._from_arb(op(hull), self.bits)

    def sin(self) -> Ball:
        return self._trig(arb.sin)

    def cos(self) -> Ball:
        return self._trig(arb.cos)
