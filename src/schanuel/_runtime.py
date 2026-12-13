"""The compiled evaluator. It never constructs Real objects or calls a solver."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from fractions import Fraction

from flint import fmpz

from .parser import _COMPARE
from .rounding import BINARY32, BINARY64, Rounding, _binary_order, _positive_mode, _round_ratio


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """An exact failing input is present only when the compiler established one."""

    code: str
    message: str
    output: str | None = None
    expression: str | None = None
    suggestion: str | None = None
    setting: str | None = None
    needed: int | None = None
    _example: tuple[tuple[str, str], ...] | None = field(default=None, repr=False)

    @property
    def example(self) -> dict[str, str] | None:
        """A reproducible grid point. None means no concrete failure was established."""
        return dict(self._example) if self._example is not None else None

    def __str__(self):
        parts = []
        if self.output:
            parts.append(f"Output {self.output!r}.")
        parts.append(self.message.rstrip(".") + "." if self._example else self.message)
        if self._example:
            parts.append("Failing input " + ", ".join(f"{k}={v}" for k, v in self._example) + ".")
        if self.suggestion:
            parts.append(self.suggestion)
        return " ".join(parts)


class CompileError(ValueError):
    """The requested formula could not be certified under its contract."""

    def __init__(
        self,
        message,
        *,
        code="invalid",
        expression=None,
        suggestion=None,
        example=None,
        setting=None,
        needed=None,
    ):
        self.diagnostic = Diagnostic(
            code,
            message,
            expression=expression,
            suggestion=suggestion,
            setting=setting,
            needed=needed,
            _example=example,
        )
        super().__init__(str(self.diagnostic))

    def locate(self, name, term):
        self.diagnostic = replace(
            self.diagnostic, output=name, expression=self.diagnostic.expression or str(term)
        )
        self.args = (str(self.diagnostic),)


class InputError(ValueError):
    """An input is outside a compiled formula's contract."""

    def __init__(self, message, *, row=None):
        self.row = row
        super().__init__(f"Row {row}. {message}" if row is not None else message)


_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def _digits(text: str) -> int:
    # Stay below Python's smallest configurable decimal integer limit.
    return int(text) if len(text) <= 600 else int(fmpz(text))


def _units(value, places: int, scale: int) -> int:
    """Convert a decimal exactly, without consulting the decimal context."""
    if type(value) is int:
        return value * scale
    if type(value) is Fraction:
        if scale % value.denominator:
            raise ValueError
        return value.numerator * (scale // value.denominator)
    if type(value) is str:
        if not _DECIMAL.fullmatch(value):
            raise ValueError
        whole, _, tail = value.lstrip("+-").partition(".")
        tail = tail.rstrip("0")
        if len(tail) > places:
            raise ValueError
        coefficient = _digits(whole + tail or "0")
        result = coefficient * (10 ** (places - len(tail)) if tail else scale)
        return -result if value.startswith("-") else result
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError
    if not value:
        return 0
    sign, digits, exponent = value.as_tuple()
    shift = exponent + places
    if shift < 0:
        if -shift >= len(digits) or any(digits[shift:]):
            raise ValueError
        digits, shift = digits[:shift], 0
    result = _digits("".join(map(str, digits))) * 10**shift
    return -result if sign else result


def _fixed(units: int, places: int, negative: bool = False) -> str:
    sign = "-" if units < 0 or (not units and negative) else ""
    digits = str(abs(units)) if units.bit_length() < 2000 else fmpz(abs(units)).str()
    digits = digits.zfill(places + 1)
    if places:
        digits = digits[:-places] + "." + digits[-places:]
    return sign + digits


@dataclass(frozen=True, slots=True, init=False)
class Input:
    """An inclusive decimal grid. Input(1, 10) permits integers from 1 to 10.

    Input(0, 100, places=2) permits amounts from 0.00 through 100.00 in cents.
    """

    lower: int
    upper: int
    places: int
    scale: int = field(repr=False)
    _chars: int = field(repr=False)
    _width: int = field(repr=False)

    def __init__(self, minimum, maximum, *, places: int = 0):
        if type(places) is not int or not 0 <= places <= 100_000:
            raise ValueError("Choose an input scale from 0 to 100,000 decimal places.")
        scale = 10**places
        try:
            if any(type(x) is Decimal and x.adjusted() > 100_000 for x in (minimum, maximum)):
                raise ValueError
            lo, hi = (_units(x, places, scale) for x in (minimum, maximum))
        except ValueError:
            raise ValueError(f"Use exact endpoints with at most {places} decimal places.") from None
        if lo > hi:
            raise ValueError("The minimum must be at most the maximum.")
        object.__setattr__(self, "lower", lo)
        object.__setattr__(self, "upper", hi)
        object.__setattr__(self, "places", places)
        object.__setattr__(self, "scale", scale)
        width = max(len(_fixed(lo, places)), len(_fixed(hi, places)))
        object.__setattr__(self, "_chars", max(64, width + 8))
        object.__setattr__(self, "_width", max(abs(lo), abs(hi)).bit_length())

    @property
    def minimum(self) -> Fraction:
        return Fraction(self.lower, self.scale)

    @property
    def maximum(self) -> Fraction:
        return Fraction(self.upper, self.scale)

    def __repr__(self) -> str:
        lo, hi = (_fixed(n, self.places) for n in (self.lower, self.upper))
        return f"Input({lo!r}, {hi!r}, places={self.places})"

    def read(self, name: str, value) -> int:
        # Reject oversized encodings and extreme exponents before expansion.
        width = self._width
        try:
            if type(value) is str and len(value) > self._chars:
                raise ValueError
            if type(value) is int and value.bit_length() > width:
                raise ValueError
            if type(value) is Fraction and (
                value.numerator.bit_length() > width or value.denominator > self.scale
            ):
                raise ValueError
            if type(value) is Decimal and (
                not value.is_finite()
                or value.adjusted() > self._chars
                or len(value.as_tuple().digits) > self._chars
            ):
                raise ValueError
            ticks = _units(value, self.places, self.scale)
            if self.lower <= ticks <= self.upper:
                return ticks
        except ValueError:
            pass
        lo, hi = (_fixed(n, self.places) for n in (self.lower, self.upper))
        if not self.places:
            hint = " Send an integer instead of a float." if type(value) is float else ""
            raise InputError(f"{name} must be a whole number between {lo} and {hi}.{hint}")
        hint = ' Send a decimal as text, e.g. "1.25".' if type(value) is float else ""
        unit = "decimal place" if self.places == 1 else "decimal places"
        raise InputError(
            f"{name} must be between {lo} and {hi} with at most {self.places} {unit}.{hint}"
        )


@dataclass(frozen=True, slots=True)
class Bounds:
    """Per-call ceilings in plan instructions and mathematical integer bits."""

    strategy: str
    max_steps: int
    max_bits: int
    cases: int
    proofs: int


@dataclass(frozen=True, slots=True)
class Step:
    op: str
    a: int = 0
    b: int = 0
    message: str = ""


@dataclass(frozen=True, slots=True)
class Leaf:
    value: str | int | bool | Fraction | None


@dataclass(frozen=True, slots=True)
class Split:
    axis: int
    cut: int
    left: Leaf | Split
    right: Leaf | Split


def _sqrt_round(p: int, d: int, mode: Rounding) -> int:
    """Round sqrt(p/d) to an integer by exact squared comparisons."""
    k = math.isqrt(p // d)
    if mode is Rounding.TOWARD_POSITIVE:
        k += k * k * d < p
    elif mode in (Rounding.NEAREST_EVEN, Rounding.NEAREST_AWAY):
        half = (2 * k + 1) ** 2 * d
        k += 4 * p > half or (4 * p == half and (mode is Rounding.NEAREST_AWAY or k % 2 == 1))
    return k


def _sqrt_bits(n: int, d: int, fmt, mode: Rounding) -> int:
    """Quantize a nonnegative rational square root directly in the target format."""
    if not n:
        return 0
    exponent = max(fmt.emin, _binary_order(Fraction(n, d)) // 2)
    if exponent > fmt.emax:
        return fmt._overflow(_positive_mode(mode, False))
    shift = 2 * (fmt.fraction - exponent)
    mantissa = _sqrt_round(n << max(shift, 0), d << max(-shift, 0), mode)
    return ((exponent - fmt.emin) << fmt.fraction) + mantissa


_INTEGER_MODES = {
    "floor": Rounding.TOWARD_NEGATIVE,
    "ceil": Rounding.TOWARD_POSITIVE,
    "round": Rounding.NEAREST_EVEN,
}


def round_pair(op: str, n: int, d: int, scale: int) -> tuple[int, int]:
    """A negative scale represents rounding to a multiple of abs(scale)."""
    mode = _INTEGER_MODES[op]
    if scale < 0:
        return _round_ratio(n, -d * scale, mode) * -scale, 1
    return _round_ratio(n * scale, d, mode), scale


@dataclass(frozen=True, slots=True)
class Output:
    kind: str
    places: int
    mode: Rounding
    square_root: bool = False

    def emit(self, n: int, d: int):
        if self.kind == "boolean":
            return bool(n)
        if self.kind == "fraction":
            return Fraction(n, d)
        if self.kind == "fixed":
            if self.square_root:
                units = _sqrt_round(n * 10 ** (2 * self.places), d, self.mode)
            else:
                units = _round_ratio(n * 10**self.places, d, self.mode)
            return _fixed(units, self.places, n < 0)
        fmt = BINARY32 if self.kind == "f32" else BINARY64
        if self.square_root:
            return _sqrt_bits(n, d, fmt, self.mode)
        prefix = fmt.sign_bit if n < 0 else 0
        return prefix | fmt._quantize(Fraction(abs(n), d), _positive_mode(self.mode, n < 0))


def execute(steps: tuple[Step, ...], inputs: tuple[int, ...]) -> list[tuple[int, int]]:
    """Every register is an unreduced signed numerator and positive denominator."""
    registers = []
    for step in steps:
        op, a, b = step.op, step.a, step.b
        if op == "input":
            pair = inputs[a], b
        elif op == "constant":
            pair = a, b
        elif op == "guard":
            if not registers[a][0]:
                raise InputError(f"Inputs must satisfy {step.message}.")
            pair = 1, 1
        elif op in _INTEGER_MODES:
            pair = round_pair(op, *registers[a], b)
        elif op in ("neg", "abs"):
            n, d = registers[a]
            pair = (-n if op == "neg" else abs(n)), d
        else:
            n, d = registers[a]
            m, e = registers[b]
            if op == "add_same":
                pair = n + m, d
            elif op == "sub_same":
                pair = n - m, d
            elif op == "+":
                pair = n * e + m * d, d * e
            elif op == "-":
                pair = n * e - m * d, d * e
            elif op == "*":
                pair = n * m, d * e
            elif op == "/":
                if m == 0:
                    raise ArithmeticError("A compiled denominator failed its nonzero proof.")
                pair = (n * e, d * m) if m > 0 else (-n * e, -d * m)
            elif op.startswith("sqrt"):
                # sqrt(n/d) is greater than every strictly negative m/e.
                left, right = (1, 0) if m < 0 else (n * e * e, m * m * d)
                pair = int(_COMPARE[op[4:]](left, right)), 1
            elif op in ("min", "max"):
                lower = n * e < m * d
                pair = registers[a if lower == (op == "min") else b]
            else:
                pair = int(_COMPARE[op](n * e, m * d)), 1
        registers.append(pair)
    return registers


@dataclass(frozen=True, slots=True)
class Result:
    """One final conversion or lookup, after the shared guarded program."""

    name: str | None
    index: int
    output: Output
    tree: Split | Leaf | None = None

    def get(self, registers, ticks):
        tree = self.tree
        if tree is None:
            return self.output.emit(*registers[self.index])
        while isinstance(tree, Split):
            tree = tree.left if ticks[tree.axis] <= tree.cut else tree.right
        if tree.value is None:
            raise ArithmeticError("An excluded region passed its input checks.")
        return tree.value


def _tree_record(node):
    if node is None:
        return None
    if isinstance(node, Split):
        return [node.axis, hex(node.cut), _tree_record(node.left), _tree_record(node.right)]
    value = node.value
    if type(value) is int:
        value = hex(value)
    elif isinstance(value, Fraction):
        value = [hex(value.numerator), hex(value.denominator)]
    return [value]


def program_record(steps, results):
    """Serialize register operands in hex, independent of Python's decimal size cap."""
    return {
        "steps": [[s.op, hex(s.a), hex(s.b), s.message] for s in steps],
        "outputs": [
            [
                r.name,
                r.output.kind,
                r.output.places,
                r.output.mode.value,
                r.output.square_root,
                r.index,
                _tree_record(r.tree),
            ]
            for r in results
        ],
    }
