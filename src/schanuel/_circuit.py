"""Build a straight-line rational program and prove bounds without sampling inputs."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from ._formula import Term, exact_constant
from ._runtime import CompileError, Input, Output, Step
from .parser import _COMPARE, as_real


class NeedsCover(Exception):
    """The expression needs interval subdivision or singleton evaluation."""


@dataclass(frozen=True, slots=True)
class Facts:
    # An enclosure for the value and bounds for the *unreduced* integer pair.
    lo: Fraction
    hi: Fraction
    n: int
    d: int


class Circuit:
    def __init__(self, inputs: dict[str, Input], max_bits: int, max_steps: int):
        self.inputs = inputs
        self.max_bits = max_bits
        self.max_steps = max_steps
        self.width = 1
        self.steps = []
        self.facts = []
        self.registers = {}
        self.nonzero = set()
        self.nonnegative = set()
        self.distinct = set()
        self.ordered = set()
        self.constants = {}
        for axis, (name, spec) in enumerate(inputs.items()):
            size = max(abs(spec.lower), abs(spec.upper))
            self.registers[Term("input", text=name)] = self.put(
                Step("input", axis, spec.scale),
                Facts(spec.minimum, spec.maximum, size, spec.scale),
            )

    def bound(self, *values):
        self.width = max(self.width, *(v.bit_length() for v in values))
        if self.width > self.max_bits:
            raise CompileError(
                f"The calculation needs up to {self.width} integer bits here. "
                f"Increase max_bits above {self.max_bits} or narrow the inputs."
            )

    def put(self, step, facts):
        self.bound(facts.n, facts.d)
        if len(self.steps) >= self.max_steps:
            raise CompileError(
                f"This formula exceeds max_steps={self.max_steps}. "
                "Simplify the formula or increase max_steps."
            )
        index = len(self.steps)
        self.steps.append(step)
        self.facts.append(facts)
        if facts.lo > 0 or facts.hi < 0:
            self.nonzero.add(index)
        if facts.lo >= 0:
            self.nonnegative.add(index)
        return index

    def constant(self, q):
        if q not in self.constants:
            n, d = q.numerator, q.denominator
            self.constants[q] = self.put(Step("constant", n, d), Facts(q, q, abs(n), d))
        return self.constants[q]

    def binary(self, op, a, b, denominator=None):
        x, y = self.facts[a], self.facts[b]
        if op in _COMPARE or op in ("min", "max"):
            self.bound(x.n * y.d, x.d * y.n)
            if op in _COMPARE:
                facts = Facts(Fraction(0), Fraction(1), 1, 1)
            else:
                select = min if op == "min" else max
                facts = Facts(select(x.lo, y.lo), select(x.hi, y.hi), max(x.n, y.n), max(x.d, y.d))
        elif op in ("+", "-"):
            if op == "+":
                lo, hi = x.lo + y.lo, x.hi + y.hi
            else:
                lo, hi = x.lo - y.hi, x.hi - y.lo
            facts = Facts(lo, hi, x.n * y.d + y.n * x.d, x.d * y.d)
        elif op == "*":
            ends = (x.lo * y.lo, x.lo * y.hi, x.hi * y.lo, x.hi * y.hi)
            lo = max(0, min(ends)) if a == b else min(ends)
            facts = Facts(lo, max(ends), x.n * y.n, x.d * y.d)
        elif op == "/":
            if b not in self.nonzero:
                raise CompileError(
                    f"The denominator {denominator} may be zero. Narrow its range "
                    f'or add require="{denominator} != 0".'
                )
            n, d = x.n * y.d, x.d * y.n
            if y.lo <= 0 <= y.hi:
                # A guard excludes zero. Even with no separation estimate,
                # the resulting denominator is a positive integer.
                lo, hi = Fraction(-n), Fraction(n)
            else:
                ends = (x.lo / y.lo, x.lo / y.hi, x.hi / y.lo, x.hi / y.hi)
                lo, hi = min(ends), max(ends)
            facts = Facts(lo, hi, n, d)
        else:
            raise NeedsCover
        index = self.put(Step(op, a, b), facts)
        if op in ("*", "/") and a in self.nonzero and b in self.nonzero:
            self.nonzero.add(index)
        if op == "-" and (a, b) in self.distinct:
            self.nonzero.add(index)
        if op == "-" and (a, b) in self.ordered:
            self.nonnegative.add(index)
        return index

    def power(self, a, k, term):
        if k.bit_length() > self.max_steps:
            raise CompileError("This power exceeds max_steps. Use a smaller exponent.")
        if k == 0:
            return self.constant(Fraction(1))
        result = None
        m = abs(k)
        while m:
            if m & 1:
                result = a if result is None else self.binary("*", result, a)
            m >>= 1
            if m:
                a = self.binary("*", a, a)
        if k < 0:
            return self.binary("/", self.constant(Fraction(1)), result, term)
        return result

    def lower(self, term: Term) -> int:
        if term in self.registers:
            return self.registers[term]
        op, args = term.op, term.args
        if op in _COMPARE:
            result = self.binary(op, *(self.lower(a) for a in args))
        elif term.closed:
            q = exact_constant(term)
            if q is None:
                raise NeedsCover
            result = self.constant(q)
        elif op in ("+", "-", "*", "/"):
            result = self.binary(op, self.lower(args[0]), self.lower(args[1]), args[1])
        elif op == "^" and args[1].closed:
            # General powers in the eager real API require a positive
            # base. Only a syntactically rational exponent takes its
            # integer branch, even when a theorem gives it integer value.
            q = as_real(args[1].evaluate({})).rational
            if q is None or q.denominator != 1:
                raise NeedsCover
            result = self.power(self.lower(args[0]), q.numerator, term)
        elif op in ("neg", "abs") and len(args) == 1:
            a = self.lower(args[0])
            x = self.facts[a]
            lo, hi = (-x.hi, -x.lo) if op == "neg" else (0, max(abs(x.lo), abs(x.hi)))
            result = self.put(Step(op, a), Facts(lo, hi, x.n, x.d))
            if a in self.nonzero:
                self.nonzero.add(result)
        elif op in ("min", "max") and args:
            result = self.lower(args[0])
            for arg in args[1:]:
                result = self.binary(op, result, self.lower(arg))
        else:
            raise NeedsCover
        self.registers[term] = result
        return result

    def guard(self, term: Term, text: str):
        if term.op not in _COMPARE:
            raise CompileError('Each requirement must be a comparison, e.g. "people > 0".')
        try:
            check = self.lower(term)
        except NeedsCover:
            raise CompileError("Use rational arithmetic in input requirements.") from None
        self.put(Step("guard", check, message=text), Facts(Fraction(1), Fraction(1), 1, 1))
        a, b = (self.registers[t] for t in term.args)
        op = term.op
        if op in ("<", "<="):
            a, b = b, a
            op = ">" if op == "<" else ">="
        x, y = self.facts[a], self.facts[b]
        if (
            (op == ">" and x.hi <= y.lo)
            or (op == ">=" and x.hi < y.lo)
            or (op == "=" and (x.hi < y.lo or x.lo > y.hi))
            or (op == "!=" and x.lo == x.hi == y.lo == y.hi)
            or (a == b and op in (">", "!="))
        ):
            raise CompileError(f"No inputs can satisfy {text}.")
        if op in (">", "!="):
            self.distinct.update(((a, b), (b, a)))
            if y.lo == y.hi == 0:
                self.nonzero.add(a)
            if x.lo == x.hi == 0:
                self.nonzero.add(b)
        if op in (">", ">=", "="):
            self.ordered.add((a, b))
            if y.lo >= 0:
                self.nonnegative.add(a)
            if op == ">" and y.lo >= 0 or y.lo > 0:
                self.nonzero.add(a)
            if op == ">" and x.hi <= 0 or x.hi < 0:
                self.nonzero.add(b)

    def finish(self, term: Term, output: Output):
        if output.kind == "fixed" and term.op in ("hypot", "sqrt") and term.args:
            if term.op == "hypot":
                indices = [self.lower(arg) for arg in term.args]
                index = self.binary("*", indices[0], indices[0])
                for a in indices[1:]:
                    index = self.binary("+", index, self.binary("*", a, a))
            elif len(term.args) == 1:
                index = self.lower(term.args[0])
            else:
                raise CompileError("sqrt needs one argument.")
            if index not in self.nonnegative:
                raise CompileError(
                    f"The input to {term.op} may be negative. "
                    f'Add require="{term.args[0]} >= 0" or narrow the range.'
                )
            output = Output("sqrt", output.places, output.mode)
        else:
            index = self.lower(term)
        x = self.facts[index]
        if output.kind == "fixed":
            scale = 10**output.places
            self.bound(scale, x.n * scale + 1, 2 * x.d)
        elif output.kind == "sqrt":
            scale = 10 ** (2 * output.places)
            p = x.n * scale
            self.bound(scale, 4 * p, (2 * math.isqrt(p) + 1) ** 2 * x.d)
        elif output.kind in ("f32", "f64"):
            # Subnormal quantum determines the greatest possible left
            # shift of a numerator. The denominator shift is smaller.
            shift = 149 if output.kind == "f32" else 1074
            self.bound(max(x.n, x.d) << (shift + 2))
        return index, output
