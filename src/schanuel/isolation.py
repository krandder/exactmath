"""Real polynomial roots over the field of earlier elementary expressions.

All polynomial coefficient lists are in ascending order. Every field
operation and sign query in construction refers to an earlier tower. Only
after square-free decomposition and exact isolation is a new node created.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from math import lcm
from typing import TYPE_CHECKING

from flint import arb, arb_poly

from .algebraic import Algebraic
from .ball import _arb

if TYPE_CHECKING:
    from .real import Real


@dataclass(frozen=True, slots=True)
class Bracket:
    """A dyadic open interval isolating one simple root with opposite signs."""

    left: Fraction
    right: Fraction
    left_sign: int
    index: int

    def enclose(self, coefficients: Sequence[arb], bits: int) -> arb:
        """Interval Newton with sign bisection as a convergent backstop."""
        p = arb_poly(list(coefficients))
        derivative = p.derivative()
        lo, hi = self.left, self.right
        for depth in range(bits + 1):
            hull = _arb(lo).union(_arb(hi))
            # For the actual polynomial and its selected root r, the mean
            # value theorem gives r = m - P(m)/P'(ξ), with ξ inside the hull.
            # A failed contraction never discards the original sign bracket.
            if depth < 8 or depth & (depth - 1) == 0:
                x = hull
                for _ in range(bits.bit_length() + 4):
                    if x.rel_one_accuracy_bits() >= max(2, bits - 12):
                        return x
                    slope = derivative(x)
                    if not slope.is_finite() or slope.contains(0):
                        break
                    m = x.mid()
                    new = m - p(m) / slope
                    if not new.is_finite() or not new.rad() < x.rad():
                        break
                    x = new
                # Ill-conditioned roots can lose many bits to coefficient
                # uncertainty. A certified half-precision enclosure already
                # converges as bits grows. Starting over with bisection
                # cannot recover the information lost in those coefficients.
                if x.rel_one_accuracy_bits() >= max(2, bits // 2):
                    return x
            mid = (lo + hi) / 2
            # Even if the true root is exactly the midpoint, at least one
            # quartile has a strictly separated sign as precision increases.
            for point in (mid, (lo + mid) / 2, (mid + hi) / 2):
                value = p(_arb(point))
                if value.is_zero():
                    return _arb(point)
                if value > 0 or value < 0:
                    if (1 if value > 0 else -1) == self.left_sign:
                        lo = point
                    else:
                        hi = point
                    break
            else:
                return hull
        return _arb(lo).union(_arb(hi))


def _trim(p: list[Real]) -> list[Real]:
    while p and p[-1].is_zero():
        p.pop()
    return p


def _monic(p: list[Real]) -> list[Real]:
    return [a / p[-1] for a in p] if p else []


def _derivative(p: list[Real]) -> list[Real]:
    return [a * j for j, a in enumerate(p) if j]


def _division(p: list[Real], divisor: list[Real]) -> tuple[list[Real], list[Real]]:
    from .real import Real

    if not divisor:
        raise ZeroDivisionError("polynomial division by zero")
    r = p.copy()
    q = [Real(0)] * max(0, len(r) - len(divisor) + 1)
    while len(r) >= len(divisor):
        shift = len(r) - len(divisor)
        # The leading coefficient cancels by field division. Popping it
        # avoids making a redundant dependency test at every iteration.
        factor = r.pop() / divisor[-1]
        q[shift] = factor
        for j, c in enumerate(divisor[:-1]):
            r[j + shift] -= factor * c
        _trim(r)
    return q, r


def _quotient(p: list[Real], d: list[Real]) -> list[Real]:
    quotient, remainder = _division(p, d)
    if remainder:
        raise ArithmeticError("inexact square-free polynomial division")
    return quotient


def _gcd(a: list[Real], b: list[Real]) -> list[Real]:
    while b:
        a, b = b, _division(a, b)[1]
    return _monic(a)


def _square_free(p: list[Real]) -> list[tuple[list[Real], int]]:
    """Yun's characteristic-zero decomposition of a monic polynomial."""
    repeated = _gcd(p, _derivative(p))
    w = _quotient(p, repeated)
    factors = []
    multiplicity = 1
    while len(w) > 1:
        common = _gcd(w, repeated)
        factor = _quotient(w, common)
        if len(factor) > 1:
            factors.append((factor, multiplicity))
        w = common
        repeated = _quotient(repeated, common)
        multiplicity += 1
    return factors


def _sturm(p: list[Real]) -> list[list[Real]]:
    chain = [p, _derivative(p)]
    while len(chain[-1]) > 1:
        rem = _division(chain[-2], chain[-1])[1]
        if not rem:
            raise ArithmeticError("non-square-free Sturm input")
        chain.append([-a for a in rem])
    return chain


def _sign_at(p: list[Real], x: Fraction) -> int:
    value = p[-1]
    for c in reversed(p[:-1]):
        value = value * x + c
    return value.sign()


def _variations(chain: list[list[Real]], x: Fraction) -> tuple[int, int]:
    signs = [_sign_at(p, x) for p in chain]
    nonzero = [s for s in signs if s]
    return signs[0], sum(a != b for a, b in pairwise(nonzero))


def _isolate_factor(p: list[Real]) -> list[Real]:
    from .real import Real

    if len(p) == 2:
        return [-p[0] / p[1]]
    chain = _sturm(p)
    # A strict Cauchy bound for the monic polynomial. Outward bounds suffice.
    order = 0
    for c in p[:-1]:
        ball = c.enclose(48)
        for t in (ball.lower, ball.upper):
            if t.mantissa:
                order = max(order, t.order())
    bound = Fraction(1 << (order + 2))
    left, right = _variations(chain, -bound), _variations(chain, bound)
    if not left[0] or not right[0]:
        raise ArithmeticError("a root reached the strict Cauchy bound")
    result = []
    stack = [(-bound, bound, left, right)]
    while stack:
        lo, hi, a, b = stack.pop()
        count = a[1] - b[1]
        if count == 0:
            continue
        if count == 1:
            if a[0] * b[0] != -1:
                raise ArithmeticError("isolated simple root has inconsistent endpoint signs")
            bracket = Bracket(lo, hi, a[0], len(result))
            result.append(Real._new("polyroot", *p, data=bracket))
            continue
        if count < 0:
            raise ArithmeticError("negative Sturm root count")
        mid = (lo + hi) / 2
        middle = _variations(chain, mid)
        # Keep endpoints off roots. There are at most degree(p) forbidden
        # dyadics, so this also gives a uniform contraction for fixed p.
        while not middle[0]:
            mid = (lo + mid) / 2
            middle = _variations(chain, mid)
        stack.append((mid, hi, middle, b))
        stack.append((lo, mid, a, middle))
    return result


def real_roots(coefficients: Iterable) -> list[tuple[Real, int]]:
    """Distinct real polynomial roots in increasing order with multiplicities.

    Coefficients are earlier real expressions in ascending degree. Rational
    polynomials use FLINT directly. General coefficients use exact Euclidean
    division and Sturm isolation, then a new simple-root tower variable.
    """
    from .real import Real

    p = _trim([Real(a) for a in coefficients])
    if not p:
        raise ValueError("zero polynomial has no finite root list")
    if len(p) == 1:
        return []
    if all(c.rational is not None for c in p):
        den = lcm(*(c.rational.denominator for c in p))
        ints = [int(c.rational * den) for c in p]
        return [(Real(a), m) for a, m in Algebraic.real_roots(ints)]
    # An exact zero root has its multiplicity in the first nonzero
    # coefficient. Remove it before isolation so refinement around zero
    # never depends on the cancellation in that coefficient.
    zeros = next(j for j, c in enumerate(p) if not c.is_zero())
    if zeros:
        return sorted([(Real(0), zeros), *real_roots(p[zeros:])], key=lambda pair: pair[0])
    result = []
    for factor, m in _square_free(_monic(p)):
        result.extend((a, m) for a in _isolate_factor(factor))
    return sorted(result, key=lambda pair: pair[0])
