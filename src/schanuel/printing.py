"""Exact fixed-place, significant-digit and round-trip representations."""

from __future__ import annotations

from fractions import Fraction
from typing import TYPE_CHECKING

from flint import fmpz

from .ball import workprec
from .graph import scaled_rational
from .rounding import Rounding, _BinaryFormat, round_int

if TYPE_CHECKING:
    from .real import Real


def _validate(radix: int, digits: int, minimum: int) -> None:
    if not isinstance(radix, int) or not 2 <= radix <= 36:
        raise ValueError("radix must be an integer between 2 and 36")
    if not isinstance(digits, int) or digits < minimum:
        raise ValueError(f"digit count must be an integer of at least {minimum}")


def _digits(integer: int, radix: int) -> str:
    # No process-wide change to Python's integer-to-decimal string limit.
    return fmpz(integer).str(radix)


def fixed(x: Real, places: int, radix: int, mode: Rounding) -> str:
    """Round to a multiple of radix**(-places), preserving trailing zeros."""
    _validate(radix, places, 0)
    n = round_int(x * radix**places, mode)
    sign = "-" if n < 0 or (not n and (x._negative_zero or x.sign() < 0)) else ""
    digits = _digits(abs(n), radix).zfill(places + 1)
    if places:
        digits = digits[:-places] + "." + digits[-places:]
    return sign + digits


def _rational_order(q: Fraction, radix: int) -> int:
    k = len(_digits(q.numerator, radix)) - len(_digits(q.denominator, radix))
    return k - (q < Fraction(radix) ** k)


def _order(x: Real, radix: int) -> int:
    """Find the binade in any radix. Assumes x > 0."""
    from .real import Real

    if (q := x.rational) is not None:
        return _rational_order(q, radix)
    bits = 96
    while True:
        enclosure = x.enclose(bits)
        if enclosure.lower.mantissa > 0:
            with workprec(enclosure.bits):
                lo = int(enclosure.lower._point().log_base(radix).lower().floor().fmpz())
                hi = int(enclosure.upper._point().log_base(radix).upper().floor().fmpz())
            if lo == hi:
                return lo
            if hi == lo + 1:
                return hi if x >= Real(radix) ** hi else lo
        bits = enclosure.bits * 2


def scientific(x: Real, digits: int, radix: int, mode: Rounding) -> str:
    """Significant-place rounding. Exponents are written in decimal."""
    from .real import Real

    _validate(radix, digits, 1)
    mode = Rounding(mode)
    offset = 0
    if scaled := scaled_rational(x._node, radix):
        # Exact scale cancellation matters at decimal halfway points. Never
        # expand a billion-place power just to round the leading digits.
        coefficient, offset = scaled
        x = Real(coefficient)
    s = x.sign()
    k, n = 0, 0
    if s:
        k = _order(x if s > 0 else -x, radix)
        n = round_int(x * Real(radix) ** (digits - 1 - k), mode)
        if abs(n) == radix**digits:
            k += 1
            n //= radix
    k += offset
    mantissa = _digits(abs(n), radix).zfill(digits)
    if digits > 1:
        mantissa = mantissa[:1] + "." + mantissa[1:]
    separator = "e" if radix == 10 else "@"
    return (
        ("-" if x._negative_zero or s < 0 else "")
        + mantissa
        + separator
        + ("+" if k >= 0 else "")
        + _digits(k, 10)
    )


def exact_rational(q: Fraction, radix: int = 10) -> str:
    """Finite or recurring expansion. Parentheses mark the repeating block."""
    _validate(radix, 0, 0)
    whole, rem = divmod(abs(q.numerator), q.denominator)
    head = ("-" if q < 0 else "") + _digits(whole, radix)
    if not rem:
        return head
    digits, seen = [], {}
    while rem and rem not in seen:
        seen[rem] = len(digits)
        d, rem = divmod(rem * radix, q.denominator)
        digits.append(_digits(d, radix))
    if rem:
        digits.insert(seen[rem], "(")
        digits.append(")")
    return head + "." + "".join(digits)


def _decimal_text(n: int, k: int) -> str:
    """Compact rendering of a positive significand times 10**k."""
    digits = str(n)
    point = len(digits) + k
    if point <= 0:
        plain = "0." + "0" * (-point) + digits
    elif point >= len(digits):
        plain = digits + "0" * (point - len(digits))
    else:
        plain = digits[:point] + "." + digits[point:]
    mantissa = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
    exp = mantissa + "e" + str(point - 1)
    return min((plain, exp), key=len)


def shortest(x: Real, fmt: _BinaryFormat, mode: Rounding = Rounding.NEAREST_EVEN) -> str:
    """Fewest significant decimal digits round-tripping the selected float under nearest-even.

    Search the exact rounding cell, checking both sides of its center even at
    asymmetric binade boundaries. Among equal lengths choose the closest
    decimal, then an even last digit.
    """
    raw = fmt.bits(x, mode)
    sign = "-" if raw & fmt.sign_bit else ""
    code = raw & (fmt.sign_bit - 1)
    if not code:
        return sign + "0"
    if code == fmt.infinity:
        return sign + "inf"
    q = fmt.value(code)
    lower = (fmt.value(code - 1) + q) / 2
    upper = (q + fmt.value(code + 1)) / 2
    order = _rational_order(q, 10)
    for length in range(1, (9 if fmt.total == 32 else 17) + 1):
        options = []
        # A rounding cell can cross a power of ten. Include both neighbors.
        for k in range(order - length, order - length + 3):
            scale = Fraction(10) ** k
            left = q // scale
            for n in (left, left + 1):
                if not 10 ** (length - 1) <= n < 10**length:
                    continue
                value = n * scale
                if lower < value < upper or (code % 2 == 0 and value in (lower, upper)):
                    options.append((abs(q - value), n % 2, n, k))
        if options:
            _, _, n, k = min(options)
            return sign + _decimal_text(n, k)
    raise ArithmeticError("failed to find a round-trip decimal within max_digits10")


def format_real(x: Real, spec: str) -> str:
    """Python-style sign, digit grouping and precision for f, e and %."""
    import re

    m = re.fullmatch(r"([+ -]?)([,_]?)(?:\.([0-9]+))?([fFeE%])", spec)
    if not m:
        raise ValueError(f"unsupported exact real format {spec!r}. Try '.2f', ',.2f' or '.6e'")
    sign, group, precision, kind = m.groups()
    places = int(precision) if precision else 6
    if kind in "eE":
        mantissa, power = x.to_scientific(places + 1).split("e")
        body = mantissa + kind + power[0] + power[1:].zfill(2)
    else:
        y = x * 100 if kind == "%" and not x._negative_zero else x
        body = y.to_fixed(places)
        if group:
            whole, dot, tail = body.removeprefix("-").partition(".")
            start = len(whole) % 3 or 3
            whole = group.join(
                [whole[:start], *(whole[j : j + 3] for j in range(start, len(whole), 3))]
            )
            body = ("-" if body.startswith("-") else "") + whole + dot + tail
        if kind == "%":
            body += "%"
    return (sign if sign in ("+", " ") and not body.startswith("-") else "") + body
