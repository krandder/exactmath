"""Validated expressions for exact elementary real numbers."""

from __future__ import annotations

import math
import operator
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from typing import TYPE_CHECKING

from flint import fmpz

from .algebraic import Algebraic
from .ball import Ball, Scalar, decimal_parts, rational, workprec
from .decision import Decision, decide, sign, try_sign
from .graph import (
    Node,
    algebraic_value,
    constant,
    describe,
    evaluated,
    node,
    ordered,
    scaled_rational,
)
from .rounding import BINARY32, BINARY64, Rounding, round_int

if TYPE_CHECKING:
    from .complex import Complex


# Compiling a reusable formula must capture eager domain decisions too.
# A context-local recorder bypasses the ordinary sign cache during builds.
_sign_recorder = ContextVar("exactmath_sign_recorder", default=None)


class DomainError(ValueError):
    """An exact domain condition failed for a real or complex expression."""


class Ordering(IntEnum):
    Less = -1
    Equal = 0
    Greater = 1


def _literal(value):
    return isinstance(value, (int, Fraction, Decimal, str, Algebraic, Real))


def _perfect_root(value: int, degree: int) -> int | None:
    if value in (0, 1):
        return value
    if degree >= value.bit_length():
        return None
    r = int(fmpz(value).root(degree))
    return r if r**degree == value else None


@dataclass(frozen=True, slots=True, init=False, eq=False, repr=False)
class Real:
    """An immutable expression for a defined real constant.

    Integers, Decimal and Fraction instances and decimal or p/q strings are exact.
    Call from_float explicitly to import a binary floating-point value.
    Partial operations check their domains before returning a new expression.
    """

    _node: Node
    _negative_zero: bool
    __hash__ = None

    def __init__(self, value: Real | Algebraic | Scalar = 0):
        if isinstance(value, Real):
            n = value._node
        elif isinstance(value, Algebraic):
            if not value.is_real:
                raise DomainError("nonreal algebraic input requires Complex")
            n = constant(value.rational) if value.rational is not None else node("alg", data=value)
        elif isinstance(value, (str, Decimal)) and "e" in str(value).lower():
            m, power = decimal_parts(str(value).strip())
            if abs(power) > 250_000:
                # Keep very large scientific literals in normalized form.
                # Only the digits actually supplied require storage.
                shift = len(fmpz(abs(m)).str()) - 1
                n = _times_ten(Fraction(m, 10**shift), power + shift)._node
            else:
                n = constant(Fraction(m) * Fraction(10) ** power)
        else:
            n = constant(rational(value))
        object.__setattr__(self, "_node", n)
        # A sign on a zero literal is presentation metadata only. It cannot
        # change equality, proof search, branch selection or domain checks.
        negative_zero = (
            isinstance(value, Real)
            and value._negative_zero
            or isinstance(value, str)
            and n.data == 0
            and value.strip().startswith("-")
            or isinstance(value, Decimal)
            and value.is_zero()
            and value.is_signed()
        )
        object.__setattr__(self, "_negative_zero", negative_zero)

    @classmethod
    def _new(cls, op: str, *args: Real, data=None) -> Real:
        self = object.__new__(cls)
        object.__setattr__(self, "_node", node(op, *(x._node for x in args), data=data))
        object.__setattr__(self, "_negative_zero", False)
        return self

    @classmethod
    def from_float(cls, value: float) -> Real:
        if not isinstance(value, float) or not math.isfinite(value):
            raise DomainError("expected a finite float")
        if value == 0 and math.copysign(1, value) < 0:
            return cls("-0")
        return cls(Fraction.from_float(value))

    @property
    def rational(self) -> Fraction | None:
        """Return a literal rational if already available without a search."""
        return self._node.data if self._node.op == "q" else None

    def algebraic(self) -> Algebraic:
        """Evaluate radicals and circular functions of rational multiples of π exactly."""
        return algebraic_value(self._node)

    def enclose(self, bits: int = 128) -> Ball:
        """Evaluate at the requested working precision, refining possible poles."""
        used, values = evaluated(ordered(self._node), bits)
        return Ball._from_arb(values[self._node], used)

    def ball(self, bits: int = 128) -> Ball:
        """Refine to width at most 2**(-bits) times max(1, abs(value))."""
        if not isinstance(bits, int) or bits < 2:
            raise ValueError("accuracy must be an integer of at least 2 bits")
        nodes = ordered(self._node)
        working = bits + 16
        while True:
            used, values = evaluated(nodes, working)
            with workprec(used):
                y = values[self._node]
                ball = Ball._from_arb(y, used)
                lo, hi = ball.lower._point(), ball.upper._point()
                scale = max(1, y.abs_lower())
                if (hi - lo) * (1 << bits) <= scale:
                    return ball
            working = 2 * used

    def decide(self, *, use_lll: bool = True) -> Decision:
        """Return replayable evidence for the sign of this expression."""
        return decide(self._node, use_lll=use_lll)

    def sign(self) -> int:
        recorder = _sign_recorder.get()
        if recorder is not None and self._node.op != "q":
            return recorder(self)
        return sign(self._node)

    def try_sign(self, *, max_bits: int = 256) -> int | None:
        """Try interval arithmetic alone. None means the sign is unresolved.

        max_bits caps the working precision requested for the expression.
        It is not a time limit on construction, root isolation or native work.
        """
        return try_sign(self._node, max_bits)

    def is_zero(self) -> bool:
        return self.sign() == 0

    def cmp(self, other) -> Ordering:
        return Ordering((self - Real(other)).sign())

    def try_cmp(self, other, *, max_bits: int = 256) -> Ordering | None:
        """Compare using intervals only, returning None on inconclusive bounds."""
        s = (self - Real(other)).try_sign(max_bits=max_bits)
        return None if s is None else Ordering(s)

    def round_int(self, mode: Rounding = Rounding.NEAREST_EVEN) -> int:
        return round_int(self, mode)

    def __floor__(self) -> int:
        return self.round_int(Rounding.TOWARD_NEGATIVE)

    def __ceil__(self) -> int:
        return self.round_int(Rounding.TOWARD_POSITIVE)

    def __int__(self) -> int:
        return self.round_int(Rounding.TOWARD_ZERO)

    def __round__(self, ndigits=None):
        """Round to a power of ten with ties to even, without binary floats."""
        if ndigits is None:
            return self.round_int()
        scale = Fraction(10) ** operator.index(ndigits)
        n = (self * scale).round_int()
        if not n and (self._negative_zero or self.sign() < 0):
            return Real("-0")
        return Real(n / scale)

    def __format__(self, spec: str) -> str:
        from .printing import format_real

        return format_real(self, spec) if spec else str(self)

    def to_fixed(self, places: int, radix: int = 10, mode: Rounding = Rounding.NEAREST_EVEN) -> str:
        """Round to exactly places fractional digits in radix 2 through 36."""
        from .printing import fixed

        return fixed(self, places, radix, mode)

    def to_scientific(
        self, digits: int, radix: int = 10, mode: Rounding = Rounding.NEAREST_EVEN
    ) -> str:
        """Round to digits significant figures with an explicit exponent."""
        from .printing import scientific

        return scientific(self, digits, radix, mode)

    def to_f32_bits(self, mode: Rounding = Rounding.NEAREST_EVEN) -> int:
        return BINARY32.bits(self, mode)

    def to_f64_bits(self, mode: Rounding = Rounding.NEAREST_EVEN) -> int:
        return BINARY64.bits(self, mode)

    def to_f32(self, mode: Rounding = Rounding.NEAREST_EVEN) -> float:
        """Round directly to binary32 and widen the resulting value exactly."""
        return BINARY32.as_float(self, mode)

    def to_f64(self, mode: Rounding = Rounding.NEAREST_EVEN) -> float:
        return BINARY64.as_float(self, mode)

    def __float__(self) -> float:
        return self.to_f64()

    def shortest_f32(self) -> str:
        from .printing import shortest

        return shortest(self, BINARY32)

    def shortest_f64(self) -> str:
        from .printing import shortest

        return shortest(self, BINARY64)

    def __bool__(self) -> bool:
        return not self.is_zero()

    def __eq__(self, other):
        if not isinstance(other, (int, Fraction, Decimal, Real, Algebraic)):
            return NotImplemented
        if isinstance(other, Algebraic) and not other.is_real:
            return False
        return self.cmp(other) == 0

    def __lt__(self, other):
        if not _literal(other):
            return NotImplemented
        return self.cmp(other) < 0

    def __le__(self, other):
        if not _literal(other):
            return NotImplemented
        return self.cmp(other) <= 0

    def __gt__(self, other):
        if not _literal(other):
            return NotImplemented
        return self.cmp(other) > 0

    def __ge__(self, other):
        if not _literal(other):
            return NotImplemented
        return self.cmp(other) >= 0

    def __repr__(self):
        return f"Real({self})"

    def __str__(self):
        return "-0" if self._negative_zero else describe(self._node)

    def __pos__(self):
        return self

    def __neg__(self):
        if (q := self.rational) is not None:
            if not q:
                return Real(0 if self._negative_zero else "-0")
            return Real(-q)
        if self._node.op == "neg":
            obj = object.__new__(Real)
            object.__setattr__(obj, "_node", self._node.args[0])
            object.__setattr__(obj, "_negative_zero", False)
            return obj
        return Real._new("neg", self)

    def __abs__(self):
        return -self if self._negative_zero or self.sign() < 0 else self

    def __add__(self, other):
        if not _literal(other):
            return NotImplemented
        rhs = Real(other)
        a, b = self.rational, rhs.rational
        if a == 0:
            return Real(0) if b == 0 else rhs
        if b == 0:
            return self
        if a is not None and b is not None:
            return Real(a + b)
        if (
            self._node.op == "neg"
            and self._node.args[0] is rhs._node
            or rhs._node.op == "neg"
            and rhs._node.args[0] is self._node
        ):
            return Real(0)
        if a is None and b is None and (left := scaled_rational(self._node, 10)):
            right = scaled_rational(rhs._node, 10)
            if right and abs(left[1] - right[1]) <= 1024:
                power = min(left[1], right[1])
                return _times_ten(
                    left[0] * 10 ** (left[1] - power) + right[0] * 10 ** (right[1] - power), power
                )
        return Real._new("add", self, rhs)

    __radd__ = __add__

    def __sub__(self, other):
        if not _literal(other):
            return NotImplemented
        return self + -Real(other)

    def __rsub__(self, other):
        if not _literal(other):
            return NotImplemented
        return Real(other) - self

    def __mul__(self, other):
        if not _literal(other):
            return NotImplemented
        rhs = Real(other)
        a, b = self.rational, rhs.rational
        if a == 0 or b == 0:
            return Real(0)
        if a == 1:
            return rhs
        if b == 1:
            return self
        if a is not None and b is not None:
            return Real(a * b)
        left = (a, 0) if a is not None else scaled_rational(self._node, 10)
        right = (b, 0) if b is not None else scaled_rational(rhs._node, 10)
        if left and right:
            return _times_ten(left[0] * right[0], left[1] + right[1])
        return Real._new("mul", self, rhs)

    __rmul__ = __mul__

    def __truediv__(self, other):
        if not _literal(other):
            return NotImplemented
        rhs = Real(other)
        if rhs.is_zero():
            raise ZeroDivisionError("division by exact zero")
        if self._node is rhs._node:
            return Real(1)
        if self.rational == 0:
            return Real(0)
        if (b := rhs.rational) is not None:
            return self * (1 / b)
        left = (self.rational, 0) if self.rational is not None else scaled_rational(self._node, 10)
        if left and (right := scaled_rational(rhs._node, 10)):
            return _times_ten(left[0] / right[0], left[1] - right[1])
        return Real._new("div", self, rhs)

    def __rtruediv__(self, other):
        if not _literal(other):
            return NotImplemented
        return Real(other) / self

    def __pow__(self, exponent):
        if not _literal(exponent):
            return NotImplemented
        rhs = Real(exponent)
        q = rhs.rational
        if q is None:
            if self.sign() <= 0:
                raise DomainError("general real powers require a positive base")
            return (rhs * self.log()).exp()
        if q.denominator != 1:
            return self.root(q.denominator) ** q.numerator
        n = q.numerator
        if n < 0:
            return 1 / (self**-n)
        if n == 0:
            return Real(1)
        if n == 1:
            return self
        a = self.rational
        if a is not None and (
            a in (-1, 0, 1)
            or n * max(a.numerator.bit_length(), a.denominator.bit_length()) <= 1_000_000
        ):
            return Real(a**n)
        return Real._new("pow", self, data=n)

    def __rpow__(self, other):
        return Real(other) ** self

    def root(self, degree: int) -> Real:
        if not isinstance(degree, int) or degree < 1:
            raise ValueError("root degree must be a positive integer")
        if degree == 1:
            return self
        s = self.sign()
        if s < 0:
            if degree % 2 == 0:
                raise DomainError("even root of a negative real")
            return -(-self).root(degree)
        if not s:
            return Real(0)
        if (q := self.rational) is not None:
            a, b = (_perfect_root(t, degree) for t in (q.numerator, q.denominator))
            if a is not None and b is not None:
                return Real(Fraction(a, b))
        return Real._new("root", self, data=degree)

    def sqrt(self) -> Real:
        return self.root(2)

    def exp(self) -> Real:
        return Real(1) if self.rational == 0 else Real._new("exp", self)

    def log(self) -> Real:
        if self.sign() <= 0:
            raise DomainError("real log requires a positive argument")
        return Real(0) if self.rational == 1 else Real._new("log", self)

    def sin(self) -> Real:
        return Real(0) if self.rational == 0 else Real._new("sin", self)

    def cos(self) -> Real:
        return Real(1) if self.rational == 0 else Real._new("cos", self)

    def tan(self) -> Real:
        c = self.cos()
        if c.is_zero():
            raise DomainError("tangent pole")
        return self.sin() / c

    def atan(self) -> Real:
        return Real(0) if self.rational == 0 else Real._new("atan", self)

    def asin(self) -> Real:
        d = 1 - self**2
        if d.sign() < 0:
            raise DomainError("arcsine requires -1 <= x <= 1")
        if d.is_zero():
            return self.sign() * pi / 2
        return (self / d.sqrt()).atan()

    def acos(self) -> Real:
        return pi / 2 - self.asin()

    def sinh(self) -> Real:
        return (self.exp() - (-self).exp()) / 2

    def cosh(self) -> Real:
        return (self.exp() + (-self).exp()) / 2

    def tanh(self) -> Real:
        return self.sinh() / self.cosh()


def _times_ten(q: Fraction, exponent: int) -> Real:
    if not q:
        return Real(0)
    if abs(exponent) <= 250_000:
        return Real(q * Fraction(10) ** exponent)
    # Build the compact form directly. The only denominator introduced
    # here is a power of the strictly positive integer 10.
    scale = Real._new("pow", Real(10), data=abs(exponent))
    if exponent < 0:
        scale = Real._new("div", Real(1), scale)
    return scale if q == 1 else Real._new("mul", Real(q), scale)


pi = Real._new("pi")
e = Real(1).exp()


def cmp(x, y) -> Ordering:
    return Real(x).cmp(y)


def _elementary(x) -> Real | Complex:
    from .complex import Complex

    if not isinstance(x, (Real, Complex, int, str, Fraction, Decimal, Algebraic)):
        from .tracing import Symbol

        if isinstance(x, Symbol):
            return x
    return x if isinstance(x, Complex) else Real(x)


def root(x, n: int) -> Real | Complex:
    return _elementary(x).root(n)


def sqrt(x) -> Real | Complex:
    return _elementary(x).sqrt()


def exp(x) -> Real | Complex:
    return _elementary(x).exp()


def log(x, base=None) -> Real | Complex:
    """Natural logarithm, or real logarithm to a positive base other than 1."""
    if base is None:
        return _elementary(x).log()
    from .tracing import Symbol

    if isinstance(x, Symbol) or isinstance(base, Symbol):
        from .tracing import _text

        return Symbol(f"log({_text(x)}, {_text(base)})")
    b = Real(base)
    if b <= 0 or b == 1:
        raise DomainError("The base of a logarithm must be positive and different from 1.")
    return Real(x).log() / b.log()


def sin(x) -> Real | Complex:
    return _elementary(x).sin()


def cos(x) -> Real | Complex:
    return _elementary(x).cos()


def tan(x) -> Real | Complex:
    return _elementary(x).tan()


def atan(x) -> Real | Complex:
    return _elementary(x).atan()


def asin(x) -> Real | Complex:
    return _elementary(x).asin()


def acos(x) -> Real | Complex:
    return _elementary(x).acos()


def sinh(x) -> Real | Complex:
    return _elementary(x).sinh()


def cosh(x) -> Real | Complex:
    return _elementary(x).cosh()


def tanh(x) -> Real | Complex:
    return _elementary(x).tanh()
