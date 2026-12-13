"""Prove constant outputs on a disjoint cover of the declared decimal grids."""

from __future__ import annotations

from fractions import Fraction

from flint import fmpz

from ._formula import Term, integer_exponent
from ._runtime import CompileError, InputError, Leaf, Split, _fixed, execute
from .ball import Ball, Indeterminate, workprec
from .graph import ordered
from .parser import _COMPARE, as_real
from .real import DomainError


def _power(base: Ball, k: int) -> Ball:
    if k < 0:
        return 1 / _power(base, -k)
    if k == 0:
        return Ball.point(1, base.bits)
    with workprec(base.bits):
        ends = [t._point() ** k for t in (base.lower, base.upper)]
        if k % 2 == 0 and base.sign is None:
            ends.append(Ball.point(0, base.bits).lower._point())
        return Ball._outward(min(t.lower() for t in ends), max(t.upper() for t in ends), base.bits)


def _truth(op, difference: Ball):
    lo, hi = difference.lower.mantissa, difference.upper.mantissa
    if difference.sign is not None:
        return _COMPARE[op](difference.sign, 0)
    if lo >= 0 and op in (">=", "<"):
        return op == ">="
    if hi <= 0 and op in ("<=", ">"):
        return op == "<="
    return None


class Cover:
    def __init__(
        self,
        inputs,
        guards,
        steps,
        term,
        output,
        max_cases,
        max_steps,
        max_bits,
        *,
        legacy=False,
        complex_points=False,
    ):
        self.inputs = inputs
        # An unused axis cannot affect guards, domain or output. One arbitrary
        # representative on that axis suffices in the singleton fallback.
        dependencies = {
            t.text for root in (term, *guards) for t in ordered(root) if t.op == "input"
        }
        self.axes = tuple(i for i, name in enumerate(inputs) if legacy or name in dependencies)
        self.guards = guards
        self.steps = steps
        self.term = term
        self.complex_points = complex_points
        self.output = output
        self.max_cases = max_cases
        self.max_steps = max_steps
        self.max_bits = max_bits
        self.width = 1
        if output.kind == "fixed":
            self.bound((10**output.places).bit_length())
        elif output.kind in ("f32", "f64"):
            self.bound(32 if output.kind == "f32" else 64)
        self.cases = 1
        self.depth = 0
        self.constants = {}
        self.bits = max(128, 4 * output.places + 32)

    def bound(self, bits):
        self.width = max(self.width, bits)
        if self.width > self.max_bits:
            raise CompileError(
                f"A stored answer needs {self.width} bits, exceeding max_bits={self.max_bits}.",
                code="budget",
                setting="max_bits",
                needed=self.width,
            )

    def leaf(self, value):
        if isinstance(value, Fraction):
            self.bound(max(value.numerator.bit_length(), value.denominator.bit_length()))
        elif isinstance(value, str):
            self.bound(fmpz(value.replace(".", "")).bit_length())
        return Leaf(value)

    def interval(self, t: Term, values) -> Ball:
        if t not in self.memo:
            self.memo[t] = self._interval(t, values)
        return self.memo[t]

    def _interval(self, t: Term, values) -> Ball:
        if t.op == "input":
            return values[t.text]
        if t.closed:
            if t not in self.constants:
                self.constants[t] = as_real(t.evaluate({})).enclose(self.bits)
            return self.constants[t]
        op = t.op
        args = [self.interval(arg, values) for arg in t.args]
        if len(args) == 1:
            x = args[0]
            if op == "neg":
                return -x
            if op in ("sin", "cos", "atan", "exp", "log", "sqrt"):
                return getattr(x, op)()
            if op == "ln":
                return x.log()
            if op == "abs":
                if x.sign is not None:
                    return -x if x.sign < 0 else x
                return _power(x, 2).sqrt()
        if op == "+":
            return args[0] + args[1]
        if op == "-":
            return args[0] - args[1]
        if op == "*":
            return args[0] * args[1]
        if op == "/":
            return args[0] / args[1]
        if op == "^" and (k := integer_exponent(t.args[1])) is not None:
            return _power(args[0], k)
        raise Indeterminate("No interval rule for this operation.")

    def truth(self, t, values):
        a, b = t.args
        return _truth(t.op, self.interval(a, values) - self.interval(b, values))

    def common(self, box):
        self.memo = {}
        values = {
            name: Ball.interval(Fraction(lo, spec.scale), Fraction(hi, spec.scale), self.bits)
            for (name, spec), (lo, hi) in zip(self.inputs.items(), box, strict=True)
        }
        try:
            for guard in self.guards:
                if self.truth(guard, values) is False:
                    return Leaf(None)
            if self.complex_points:
                # The ball rules below assume real intermediate operations.
                # At a singleton the original typed expression is evaluated.
                return None
            if self.term.op in _COMPARE:
                truth = self.truth(self.term, values)
                return None if truth is None else Leaf(truth)
            result = self.interval(self.term, values)
            if any(abs(t.exponent) > 100_000 for t in (result.lower, result.upper)):
                return None
            # Rounding is monotone. Equal endpoint encodings also exclude
            # a sign change between negative zero and positive zero.
            answers = [self.output.emit(q.numerator, q.denominator) for q in (result.lo, result.hi)]
            if answers[0] == answers[1]:
                return self.leaf(answers[0])
        except Indeterminate:
            pass
        return None

    def singleton(self, box):
        ticks = tuple(lo for lo, _ in box)
        try:
            execute(self.steps, ticks)
        except InputError:
            return Leaf(None)
        values = {
            name: Fraction(tick, spec.scale)
            for (name, spec), tick in zip(self.inputs.items(), ticks, strict=True)
        }
        try:
            x = self.term.evaluate(values)
            if type(x) is bool:
                return Leaf(x)
            x = as_real(x)
            if x._negative_zero:
                x = abs(x)
            if self.output.kind == "fixed":
                # Reject giant exponents before materializing a fixed-point
                # integer. This may conservatively reject broad enclosures.
                ball = x.enclose(64)
                if any(t.mantissa and t.order() >= self.max_bits for t in (ball.lower, ball.upper)):
                    raise CompileError(
                        "The fixed answer cannot be bounded within max_bits.",
                        code="budget",
                        setting="max_bits",
                    )
                return self.leaf(x.to_fixed(self.output.places, mode=self.output.mode))
            if self.output.kind == "f32":
                return Leaf(x.to_f32_bits(self.output.mode))
            if self.output.kind == "f64":
                return Leaf(x.to_f64_bits(self.output.mode))
            if x.rational is None:
                raise CompileError(
                    "Choose places or binary for a nonrational result.", code="unproved"
                )
            return self.leaf(x.rational)
        except CompileError:
            raise
        except (ValueError, ZeroDivisionError) as exc:
            domain = isinstance(exc, (DomainError, ZeroDivisionError))
            example = tuple(
                (name, _fixed(tick, spec.places))
                for (name, spec), tick in zip(self.inputs.items(), ticks, strict=True)
            )
            raise CompileError(
                f"Cannot certify this formula. {exc}",
                code="domain" if domain else "invalid",
                example=example if domain else None,
            ) from exc

    def build(self, box, depth=0):
        self.depth = max(self.depth, depth)
        if len(self.steps) + depth + 1 > self.max_steps:
            raise CompileError(
                f"The proof tree exceeds max_steps={self.max_steps}.",
                code="budget",
                setting="max_steps",
            )
        axis = max(self.axes, key=lambda i: box[i][1] - box[i][0], default=None)
        if axis is None or box[axis][0] == box[axis][1]:
            return self.singleton(box)
        common = self.common(box)
        if common is not None:
            return common
        if self.cases >= self.max_cases:
            raise CompileError(
                f"Cannot certify every input within max_cases={self.max_cases}. "
                "Narrow the range, use fewer decimal places or increase max_cases.",
                code="budget",
                setting="max_cases",
            )
        self.cases += 1
        lo, hi = box[axis]
        cut = (lo + hi) // 2
        left = box[:axis] + ((lo, cut),) + box[axis + 1 :]
        right = box[:axis] + ((cut + 1, hi),) + box[axis + 1 :]
        return Split(axis, cut, self.build(left, depth + 1), self.build(right, depth + 1))
