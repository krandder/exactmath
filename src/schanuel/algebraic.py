"""Exact real and complex algebraic numbers with certified root selection.

Polynomials use ascending degree throughout. Root indices are determined
once at a fixed starting precision. Refinement matches by overlap, never by
sorting approximate values again.
"""

from __future__ import annotations

import operator
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import combinations

from flint import acb, arb, fmpq, fmpz_mpoly_ctx, fmpz_poly

from .ball import Ball, Scalar, _arb, rational, workprec

Polynomial = tuple[int, ...]


def _poly(coefficients: Iterable[int]) -> fmpz_poly:
    values = list(coefficients)
    if not all(isinstance(c, int) for c in values):
        raise TypeError("polynomial coefficients must be integers")
    p = fmpz_poly(values)
    if not p:
        raise ValueError("zero polynomial has no finite root list")
    return p


def _coefficients(poly: fmpz_poly) -> Polynomial:
    return tuple(map(int, poly.coeffs()))


def square_free(coefficients: Iterable[int]) -> tuple[int, list[tuple[Polynomial, int]]]:
    """Return content and square-free factors with multiplicities."""
    content, factors = _poly(coefficients).factor_squarefree()
    return int(content), [(_coefficients(p), int(m)) for p, m in factors]


def resultant(left: Iterable[int], right: Iterable[int]) -> int:
    """Integer resultant of two nonzero integer polynomials."""
    return int(_poly(left).resultant(_poly(right)))


@lru_cache(maxsize=1024)
def _isolated(poly: Polynomial, bits: int) -> tuple[acb, ...]:
    """Return mutually disjoint boxes for a primitive irreducible polynomial."""
    p = fmpz_poly(list(poly))
    while True:
        with workprec(bits):
            roots = [z for z, _ in p.complex_roots()]
            if len(roots) != p.degree():
                raise ArithmeticError("root count disagrees with square-free degree")
            if all(
                z.is_finite() and (z.imag.is_zero() or not z.imag.contains(0)) for z in roots
            ) and all(not a.overlaps(b) for a, b in combinations(roots, 2)):
                return tuple(roots)
        bits *= 2


@lru_cache(maxsize=512)
def _anchors(poly: Polynomial) -> tuple[acb, ...]:
    # Stable index within an irreducible factor, real roots in increasing
    # order first. The order of nonreal conjugates has no mathematical role.
    with workprec(80):

        def key(z: acb):
            return (not z.imag.is_zero(), z.real.mid(), z.imag.mid())

        return tuple(sorted(_isolated(poly, 80), key=key))


@lru_cache(maxsize=2048)
def _refine(poly: Polynomial, index: int, bits: int) -> acb:
    anchor = _anchors(poly)[index]
    if bits <= 80:
        return anchor
    while True:
        with workprec(bits):
            matches = [r for r in _isolated(poly, bits) if r.overlaps(anchor)]
            if len(matches) == 1:
                return matches[0]
            if not matches:
                raise ArithmeticError("lost an isolated root on refinement")
        bits *= 2


@dataclass(frozen=True, slots=True)
class RootBox:
    """A rational isolating interval or rectangle for an integer polynomial."""

    polynomial: Polynomial
    real: tuple[Fraction, Fraction]
    imag: tuple[Fraction, Fraction] | None

    def count(self) -> int:
        """Independently count roots with Sturm or Collins–Krandick arithmetic."""
        from sympy import I, Poly, Rational, Symbol

        poly = Poly.from_list(list(reversed(self.polynomial)), Symbol("t"), domain="ZZ")
        lo, hi = map(Rational, self.real)
        if self.imag is not None:
            bottom, top = map(Rational, self.imag)
            lo, hi = lo + I * bottom, hi + I * top
        return int(poly.count_roots(lo, hi))


@dataclass(frozen=True, slots=True, init=False, eq=False)
class Algebraic:
    """An element of the complex algebraic closure of the rationals.

    Construct a rational with Algebraic(q). Use roots or real_roots to
    choose conjugates. The minimal polynomial is primitive over Z with
    positive leading coefficient. Equality is exact.
    """

    polynomial: Polynomial
    index: int

    def __new__(cls, value: Algebraic | Scalar = 0):
        if isinstance(value, cls):
            return value
        q = rational(value)
        return cls._new((-q.numerator, q.denominator), 0)

    @classmethod
    def _new(cls, poly: Polynomial, index: int) -> Algebraic:
        obj = object.__new__(cls)
        object.__setattr__(obj, "polynomial", poly)
        object.__setattr__(obj, "index", index)
        return obj

    @classmethod
    def roots(cls, coefficients: Iterable[int]) -> list[tuple[Algebraic, int]]:
        """All distinct roots with multiplicities, grouped by irreducible factor."""
        return list(_roots(_coefficients(_poly(coefficients))))

    @classmethod
    def real_roots(cls, coefficients: Iterable[int]) -> list[tuple[Algebraic, int]]:
        """All distinct real roots with multiplicities, in increasing order."""
        return sorted(((x, m) for x, m in cls.roots(coefficients) if x.is_real), key=lambda p: p[0])

    @classmethod
    def cos_pi(cls, multiple: Scalar) -> Algebraic:
        """Exact cos(π q) for rational q, selected among cyclotomic conjugates."""
        q = rational(multiple) % 2
        # exp(iπq) is a primitive n-th root of unity. If f annihilates
        # 2 cos(2π/n), then f(2x) annihilates every conjugate cosine.
        n = (q / 2).denominator
        p = fmpz_poly.cos_minpoly(n)
        poly = tuple(int(c) << j for j, c in enumerate(p.coeffs()))
        a = fmpq(q.numerator, q.denominator)
        return _select(poly, lambda _: acb(arb.cos_pi_fmpq(a)))

    @classmethod
    def sin_pi(cls, multiple: Scalar) -> Algebraic:
        """Exact sin(π q) for rational q."""
        return cls.cos_pi(Fraction(1, 2) - rational(multiple))

    @property
    def rational(self) -> Fraction | None:
        if len(self.polynomial) == 2:
            c, d = self.polynomial
            return Fraction(-c, d)
        return None

    @property
    def is_real(self) -> bool:
        return self.rational is not None or _anchors(self.polynomial)[self.index].imag.is_zero()

    def _ball(self, bits: int) -> acb:
        with workprec(bits):
            if (q := self.rational) is not None:
                return acb(_arb(q))
            return _refine(self.polynomial, self.index, bits)

    def enclose(self, bits: int = 128) -> tuple[Ball, Ball]:
        """Return closed dyadic enclosures of the real and imaginary parts."""
        with workprec(bits):
            z = self._ball(bits)
            return Ball._from_arb(z.real, bits), Ball._from_arb(z.imag, bits)

    def isolate(self, bits: int = 64) -> RootBox:
        """Produce and independently verify an isolating box for this conjugate."""
        while True:
            re, im = self.enclose(bits)
            pad = Fraction(1, 1 << bits)
            box = RootBox(
                self.polynomial,
                (re.lo - pad, re.hi + pad),
                None if self.is_real else (im.lo - pad, im.hi + pad),
            )
            if box.count() == 1:
                return box
            bits *= 2

    def __eq__(self, other):
        if isinstance(other, (int, Fraction)):
            return self.rational == other
        if not isinstance(other, Algebraic):
            return NotImplemented
        return (self.polynomial, self.index) == (other.polynomial, other.index)

    def __hash__(self) -> int:
        if (q := self.rational) is not None:
            return hash(q)
        return hash((self.polynomial, self.index))

    def __bool__(self) -> bool:
        return self != 0

    def __lt__(self, other: Algebraic | Scalar) -> bool:
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        rhs = Algebraic(other)
        if not self.is_real or not rhs.is_real:
            raise TypeError("nonreal algebraic numbers are unordered")
        if self == rhs:
            return False
        bits = 64
        while True:
            with workprec(bits):
                x, y = self._ball(bits).real, rhs._ball(bits).real
                if x < y or x > y:
                    return bool(x < y)
            bits *= 2

    def __le__(self, other):
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        return not Algebraic(other) < self

    def __gt__(self, other):
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        return Algebraic(other) < self

    def __ge__(self, other):
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        return not self < other

    def __neg__(self) -> Algebraic:
        if (q := self.rational) is not None:
            return Algebraic(-q)
        p = tuple(c if i % 2 == 0 else -c for i, c in enumerate(self.polynomial))
        return _select(p, lambda b: -self._ball(b))

    def __add__(self, other: Algebraic | Scalar) -> Algebraic:
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        return self._combine(Algebraic(other), "add", operator.add)

    __radd__ = __add__

    def __sub__(self, other: Algebraic | Scalar) -> Algebraic:
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        return self + -Algebraic(other)

    def __rsub__(self, other: Scalar) -> Algebraic:
        return -self + other

    def __mul__(self, other: Algebraic | Scalar) -> Algebraic:
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        return self._combine(Algebraic(other), "mul", operator.mul)

    __rmul__ = __mul__

    def __truediv__(self, other: Algebraic | Scalar) -> Algebraic:
        if not isinstance(other, (int, Fraction, str, Algebraic)):
            return NotImplemented
        rhs = Algebraic(other)
        if not rhs:
            raise ZeroDivisionError("algebraic division by zero")
        return self._combine(rhs, "div", operator.truediv)

    def __rtruediv__(self, other: Scalar) -> Algebraic:
        return Algebraic(other) / self

    def __pow__(self, n: int) -> Algebraic:
        if not isinstance(n, int):
            raise TypeError("expected an integer power")
        if n < 0:
            return (1 / self) ** (-n)
        result, base = Algebraic(1), self
        while n:
            if n & 1:
                result *= base
            n //= 2
            if n:
                base *= base
        return result

    def _combine(self, rhs: Algebraic, kind: str, op: Callable) -> Algebraic:
        if (a := self.rational) is not None and (b := rhs.rational) is not None:
            return Algebraic(op(a, b))
        poly = _eliminate(self.polynomial, rhs.polynomial, kind)
        return _select(poly, lambda b: op(self._ball(b), rhs._ball(b)))

    def conjugate(self) -> Algebraic:
        return (
            self if self.is_real else _select(self.polynomial, lambda b: self._ball(b).conjugate())
        )

    @property
    def real(self) -> Algebraic:
        return self if self.is_real else (self + self.conjugate()) / 2

    @property
    def imag(self) -> Algebraic:
        return (
            Algebraic(0) if self.is_real else (self - self.conjugate()) / (2 * Algebraic(-1).sqrt())
        )

    def root(self, n: int) -> Algebraic:
        """Principal complex nth root, with argument in (-π/n, π/n]."""
        if not isinstance(n, int) or n < 1:
            raise ValueError("root degree must be a positive integer")
        if not self or n == 1:
            return self
        p = fmpz_poly(list(self.polynomial)).inflate(n)
        return _select(_coefficients(p), lambda b: self._ball(b).root(n))

    def sqrt(self) -> Algebraic:
        return self.root(2)


@lru_cache(maxsize=1024)
def _roots(poly: Polynomial) -> tuple[tuple[Algebraic, int], ...]:
    result = []
    _, factors = _poly(poly).factor()
    for factor, mult in factors:
        p = _coefficients(factor)
        for i in range(factor.degree()):
            result.append((Algebraic._new(p, i), int(mult)))
    return tuple(result)


def _select(poly: Polynomial, target: Callable[[int], acb]) -> Algebraic:
    # The resultant guarantees at least one candidate is the target. The
    # image and every distinct root converge, so eventually only one survives.
    candidates = [r for r, _ in _roots(poly)]
    bits = 64
    while True:
        with workprec(bits):
            z = target(bits)
            if z.is_finite():
                candidates = [r for r in candidates if r._ball(bits).overlaps(z)]
                if len(candidates) == 1:
                    return candidates[0]
                if not candidates:
                    raise ArithmeticError("image is disjoint from every resultant root")
        bits *= 2


@lru_cache(maxsize=1024)
def _eliminate(f: Polynomial, g: Polynomial, kind: str) -> Polynomial:
    """An annihilator for x = a+b, ab or a/b given f(a) = g(b) = 0."""
    ring = fmpz_mpoly_ctx.get(("x", "y"))
    x, y = ring.gens()

    def subst(coeffs, t):
        value = ring.constant(0)
        for c in reversed(coeffs):
            value = value * t + c
        return value

    if kind == "add":
        left, right = subst(f, y), subst(g, x - y)
    elif kind == "mul":
        left = subst(f, y)
        right = sum(c * x**i * y ** (len(g) - i - 1) for i, c in enumerate(g))
    else:
        left, right = subst(g, y), subst(f, x * y)
    terms = left.resultant(right, 1).to_dict()
    if not terms or any(j for _, j in terms):
        raise ArithmeticError("failed to eliminate auxiliary variable")
    return tuple(int(terms.get((i, 0), 0)) for i in range(1 + max(i for i, _ in terms)))


def subresultants(left: Iterable[int], right: Iterable[int]) -> list[Polynomial]:
    """Subresultant polynomial remainder sequence over the integers."""
    from sympy import Poly, Symbol

    def convert(c):
        return Poly.from_list(list(reversed(_coefficients(_poly(c)))), Symbol("t"), domain="ZZ")

    return [
        tuple(int(c) for c in reversed(p.all_coeffs()))
        for p in convert(left).subresultants(convert(right))
    ]
