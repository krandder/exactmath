"""Complex elementary constants represented by validated real components."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from .algebraic import Algebraic
from .ball import Ball
from .real import DomainError, Real, pi


@dataclass(frozen=True, slots=True, init=False, eq=False)
class Complex:
    """Principal argument in (-π, π], with the negative real axis at +π."""

    real: Real
    imag: Real
    __hash__ = None

    def __init__(self, real=0, imag=0):
        if isinstance(real, (Complex, Algebraic)):
            a, b = Real(real.real), Real(real.imag) + imag
        else:
            a, b = Real(real), Real(imag)
        object.__setattr__(self, "real", a)
        object.__setattr__(self, "imag", b)

    def __eq__(self, other):
        if not isinstance(other, (Complex, Real, Algebraic, int, Fraction, Decimal)):
            return NotImplemented
        rhs = Complex(other)
        return self.real == rhs.real and self.imag == rhs.imag

    def is_zero(self) -> bool:
        return self.real.is_zero() and self.imag.is_zero()

    def __bool__(self):
        return not self.is_zero()

    def enclose(self, bits: int = 128) -> tuple[Ball, Ball]:
        return self.real.enclose(bits), self.imag.enclose(bits)

    def conjugate(self):
        return Complex(self.real, -self.imag)

    def __neg__(self):
        return Complex(-self.real, -self.imag)

    def __add__(self, other):
        rhs = Complex(other)
        return Complex(self.real + rhs.real, self.imag + rhs.imag)

    __radd__ = __add__

    def __sub__(self, other):
        return self + -Complex(other)

    def __rsub__(self, other):
        return -self + other

    def __mul__(self, other):
        rhs = Complex(other)
        a, b, c, d = self.real, self.imag, rhs.real, rhs.imag
        return Complex(a * c - b * d, a * d + b * c)

    __rmul__ = __mul__

    def norm_squared(self):
        return self.real**2 + self.imag**2

    def __abs__(self):
        return self.norm_squared().sqrt()

    def __truediv__(self, other):
        rhs = Complex(other)
        if rhs.is_zero():
            raise ZeroDivisionError("complex division by exact zero")
        prod = self * rhs.conjugate()
        scale = rhs.norm_squared()
        return Complex(prod.real / scale, prod.imag / scale)

    def __rtruediv__(self, other):
        return Complex(other) / self

    def __pow__(self, n):
        if not isinstance(n, int):
            return (self.log() * n).exp()
        if n < 0:
            return (1 / self) ** (-n)
        result, base = Complex(1), self
        while n:
            if n & 1:
                result *= base
            n //= 2
            if n:
                base *= base
        return result

    def arg(self) -> Real:
        x, y = self.real, self.imag
        sx = x.sign()
        if sx > 0:
            return (y / x).atan()
        sy = y.sign()
        if sx < 0:
            return (y / x).atan() + (pi if sy >= 0 else -pi)
        if sy == 0:
            raise DomainError("zero has no argument")
        return sy * pi / 2

    def exp(self):
        r = self.real.exp()
        return Complex(r * self.imag.cos(), r * self.imag.sin())

    def log(self):
        """Principal logarithm. On the cut, log(-x) = log(x) + iπ for x>0."""
        if self.is_zero():
            raise DomainError("complex log of zero")
        return Complex(self.norm_squared().log() / 2, self.arg())

    def sqrt(self):
        s = self.imag.sign()
        if s == 0:
            if self.real.sign() < 0:
                return Complex(0, (-self.real).sqrt())
            return Complex(self.real.sqrt())
        r = abs(self)
        return Complex(((r + self.real) / 2).sqrt(), s * ((r - self.real) / 2).sqrt())

    def root(self, degree: int):
        if not isinstance(degree, int) or degree < 1:
            raise ValueError("root degree must be a positive integer")
        if degree == 1 or self.is_zero():
            return self
        return self.sqrt() if degree == 2 else (self.log() / degree).exp()

    def sin(self):
        return Complex(self.real.sin() * self.imag.cosh(), self.real.cos() * self.imag.sinh())

    def cos(self):
        return Complex(self.real.cos() * self.imag.cosh(), -self.real.sin() * self.imag.sinh())

    def tan(self):
        return self.sin() / self.cos()

    def sinh(self):
        return (self.exp() - (-self).exp()) / 2

    def cosh(self):
        return (self.exp() + (-self).exp()) / 2

    def tanh(self):
        return self.sinh() / self.cosh()

    def asin(self):
        return -i * (i * self + (1 - self**2).sqrt()).log()

    def acos(self):
        return pi / 2 - self.asin()

    def atan(self):
        return ((1 + i * self).log() - (1 - i * self).log()) / (2 * i)


i = Complex(0, 1)
