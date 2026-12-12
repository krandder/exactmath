"""Text calculator shared by the command line, interactive session and local UI."""

from __future__ import annotations

from flint import fmpz

from .parser import Comparison, query
from .real import Real
from .rounding import Rounding


def automatic(x: Real, mode: Rounding = Rounding.NEAREST_EVEN) -> str:
    """Compact decimal display. Never round a tiny nonzero value to zero."""
    # Preserve everyday exact decimals and integers even when longer than
    # the default display precision. Bound this shortcut before allocating.
    q = x.rational
    if (
        q is not None
        and q.numerator.bit_length() <= 256
        and 10**20 % q.denominator == 0
        and (not q or abs(q) * 10**6 >= 1)
    ):
        return x.to_fixed(20, mode=mode).rstrip("0").rstrip(".")
    mantissa, power = x.to_scientific(20, mode=mode).split("e")
    mantissa = mantissa.rstrip("0").rstrip(".")
    k = int(fmpz(power.removeprefix("+")))
    if k < -6 or k >= 20:
        return mantissa + "e" + power
    sign = "-" if mantissa.startswith("-") else ""
    digits = mantissa.removeprefix("-").replace(".", "")
    if k < 0:
        return sign + "0." + "0" * (-k - 1) + digits
    if k + 1 >= len(digits):
        return sign + digits.ljust(k + 1, "0")
    return sign + digits[: k + 1] + "." + digits[k + 1 :]


def calc(text: str, *, places: int | None = None, **variables) -> str | bool:
    """Calculate a decimal string or answer a comparison exactly.

    >>> calc("0.1 + 0.2")
    '0.3'
    >>> calc("15% of 80")
    '12'
    >>> calc("√2", places=5)
    '1.41421'
    >>> calc("sin(30°) = 1/2")
    True
    >>> calc("price * (1 + tax)", price="19.99", tax="0.075", places=2)
    '21.49'

    Use parse(text) to keep the exact number for further arithmetic.
    """
    item = query(text, variables=variables)
    if isinstance(item, Comparison):
        return item.truth(item.left.cmp(item.right))
    return automatic(item) if places is None else item.to_fixed(places)


def explain_error(exc: Exception) -> str:
    """Give a calculator user a useful next step after a domain error."""
    if isinstance(exc, ZeroDivisionError):
        return "You can’t divide by zero. Check the number below the fraction bar."
    if isinstance(exc, RecursionError):
        return "There are too many nested operations. Try a shorter expression."
    message = str(exc)
    return {
        "even root of a negative real": "A negative number has no real even root. Try sqrt(9).",
        "real log requires a positive argument": "The logarithm needs a number greater than zero.",
        "tangent pole": "Tangent is undefined at this angle. Try tan(45°).",
        "arcsine requires -1 <= x <= 1": "The input must be between −1 and 1, inclusive.",
        "general real powers require a positive base": "Use a positive base for this power.",
    }.get(message, message)
