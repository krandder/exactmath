"""Exact integer and IEEE 754 rounding with rational boundary decisions."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import TYPE_CHECKING

from .ball import Dyadic

if TYPE_CHECKING:
    from .real import Real


class Rounding(str, Enum):
    NEAREST_EVEN = "nearest-even"
    NEAREST_AWAY = "nearest-away"
    TOWARD_POSITIVE = "toward-positive"
    TOWARD_NEGATIVE = "toward-negative"
    TOWARD_ZERO = "toward-zero"


_EVEN = Rounding.NEAREST_EVEN
_AWAY = Rounding.NEAREST_AWAY
_UP = Rounding.TOWARD_POSITIVE
_DOWN = Rounding.TOWARD_NEGATIVE
_ZERO = Rounding.TOWARD_ZERO


def _ratio(q: Fraction, mode: Rounding) -> int:
    """Round a rational to an integer, including negative ties."""
    return _round_ratio(q.numerator, q.denominator, mode)


def _round_ratio(numerator: int, denominator: int, mode: Rounding) -> int:
    """The denominator is positive. Cancellation is unnecessary for rounding."""
    n, r = divmod(numerator, denominator)
    if not r or mode is _DOWN:
        return n
    if mode is _UP:
        return n + 1
    if mode is _ZERO:
        return n + (numerator < 0)
    twice = 2 * r
    tie_up = (n & 1) if mode is _EVEN else numerator > 0
    return n + int(twice > denominator or (twice == denominator and tie_up))


def _dyadic_integer(x: Dyadic, mode: Rounding) -> int:
    if not x.mantissa:
        return 0
    if x.order() < -1:
        if mode is _UP and x.mantissa > 0:
            return 1
        if mode is _DOWN and x.mantissa < 0:
            return -1
        return 0
    return _ratio(x.fraction, mode)


def round_int(x: Real, mode: Rounding = _EVEN) -> int:
    mode = Rounding(mode)
    if (q := x.rational) is not None:
        return _ratio(q, mode)
    bits = 96
    while True:
        interval = x.enclose(bits)
        lo, hi = (_dyadic_integer(t, mode) for t in (interval.lower, interval.upper))
        if lo == hi:
            return lo
        if hi == lo + 1:
            if mode in (_EVEN, _AWAY):
                boundary = Fraction(2 * lo + 1, 2)
            elif mode is _UP or (mode is _ZERO and lo < 0):
                boundary = Fraction(lo)
            else:
                boundary = Fraction(hi)
            side = x.cmp(boundary)
            if not side:
                return _ratio(boundary, mode)
            return lo if side < 0 else hi
        bits = 2 * interval.bits


def _positive_mode(mode: Rounding, negative: bool) -> Rounding:
    """Apply a directed mode to the magnitude of a signed real."""
    if mode is _ZERO:
        return _DOWN
    if negative:
        if mode is _UP:
            return _DOWN
        if mode is _DOWN:
            return _UP
    return mode


def _scale(q: Fraction, exponent: int) -> Fraction:
    if exponent >= 0:
        return Fraction(q.numerator << exponent, q.denominator)
    return Fraction(q.numerator, q.denominator << -exponent)


def _binary_order(q: Fraction) -> int:
    """Floor of log2(q) for q > 0, with a single exact comparison."""
    a, b = q.numerator, q.denominator
    k = a.bit_length() - b.bit_length()
    below = a < (b << k) if k >= 0 else (a << -k) < b
    return k - below


@dataclass(frozen=True, slots=True)
class _BinaryFormat:
    total: int
    fraction: int
    emax: int

    @property
    def emin(self) -> int:
        return 1 - self.emax

    @property
    def sign_bit(self) -> int:
        return 1 << (self.total - 1)

    @property
    def infinity(self) -> int:
        return (2 * self.emax + 1) << self.fraction

    def value(self, code: int) -> Fraction:
        """Unsigned lattice value, extending infinity's code to the next binade."""
        if not 0 <= code <= self.infinity:
            raise ValueError("invalid magnitude code")
        biased, tail = divmod(code, 1 << self.fraction)
        if biased:
            tail += 1 << self.fraction
        return _scale(Fraction(tail), max(1, biased) - self.emax - self.fraction)

    def _overflow(self, mode: Rounding) -> int:
        return self.infinity - (mode is _DOWN)

    def _quantize(self, q: Fraction, mode: Rounding) -> int:
        """Magnitude rounding. A carry advances the encoding by exactly one."""
        if not q:
            return 0
        exponent = max(self.emin, _binary_order(q))
        if exponent > self.emax:
            return self._overflow(mode)
        mantissa = _ratio(_scale(q, self.fraction - exponent), mode)
        return ((exponent - self.emin) << self.fraction) + mantissa

    def _endpoint(self, endpoint: Dyadic, mode: Rounding) -> int:
        if endpoint.mantissa <= 0:
            # The magnitude is known nonnegative even for a broad enclosure.
            return 0
        order = endpoint.order()
        if order > self.emax:
            return self._overflow(mode)
        if order < self.emin - self.fraction - 1:
            return int(mode is _UP)
        return self._quantize(endpoint.fraction, mode)

    def bits(self, x: Real, mode: Rounding = _EVEN) -> int:
        mode = Rounding(mode)
        sign = x.sign()
        if not sign:
            return self.sign_bit if x._negative_zero else 0
        prefix = self.sign_bit if sign < 0 else 0
        mode = _positive_mode(mode, sign < 0)
        if (q := x.rational) is not None:
            return prefix | self._quantize(abs(q), mode)
        magnitude = -x if sign < 0 else x
        bits = self.fraction + 32
        while True:
            interval = magnitude.enclose(bits)
            lo, hi = (self._endpoint(t, mode) for t in (interval.lower, interval.upper))
            if lo == hi:
                return prefix | lo
            if hi == lo + 1:
                if mode is _DOWN:
                    boundary = self.value(hi)
                elif mode is _UP:
                    boundary = self.value(lo)
                else:
                    boundary = (self.value(lo) + self.value(hi)) / 2
                side = magnitude.cmp(boundary)
                code = (lo if side < 0 else hi) if side else self._quantize(boundary, mode)
                return prefix | code
            bits = 2 * interval.bits

    def as_float(self, x: Real, mode: Rounding = _EVEN) -> float:
        raw = self.bits(x, mode).to_bytes(self.total // 8, "big")
        return struct.unpack(">f" if self.total == 32 else ">d", raw)[0]


BINARY32 = _BinaryFormat(32, 23, 127)
BINARY64 = _BinaryFormat(64, 52, 1023)
