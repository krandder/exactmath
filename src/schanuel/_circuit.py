"""Build a straight-line rational program and prove bounds without sampling inputs."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ._cuts import NeedsCover, reduce_output
from ._formula import Term, exact_constant, integer_exponent
from ._runtime import CompileError, Input, Output, Step, round_pair
from .parser import _COMPARE, as_real
from .rounding import BINARY32, BINARY64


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

    def negate(self, index):
        x = self.facts[index]
        result = self.put(Step("neg", index), Facts(-x.hi, -x.lo, x.n, x.d))
        if index in self.nonzero:
            self.nonzero.add(result)
        return result

    def positive(self, index, term):
        if index not in self.nonnegative or index not in self.nonzero:
            raise CompileError(
                f"The logarithm needs a positive input. "
                f'Add require="{term} > 0" or narrow the range.'
            )

    def defined(self, term):
        """Prove a discarded subexpression is a defined real on the whole grid."""
        if term.closed:
            as_real(term.evaluate({}))
        elif term.op in ("+", "-", "*", "neg"):
            for arg in term.args:
                self.defined(arg)
        elif term.op == "/" and term.args[1].closed:
            self.defined(term.args[0])
            if as_real(term.args[1].evaluate({})).is_zero():
                raise CompileError("The denominator is zero.")
        elif term.op in ("sin", "cos", "atan", "exp") and len(term.args) == 1:
            self.defined(term.args[0])
        else:
            self.lower(term)

    @staticmethod
    def square_base(term):
        if term.op == "^" and term.args[1].op == "number" and term.args[1].text == "2":
            return term.args[0]
        if term.op == "*" and term.args[0] == term.args[1]:
            return term.args[0]
        return None

    def unit_circle(self, terms):
        a, b = map(self.square_base, terms)
        if a is None or b is None or {a.op, b.op} != {"sin", "cos"}:
            return False
        if len(a.args) != 1 or a.args != b.args:
            return False
        self.defined(a.args[0])
        return True

    def rounded(self, term):
        op, args = term.op, term.args
        if len(args) == 1:
            places = 0
        elif op == "round" and len(args) == 2:
            places = integer_exponent(args[1])
            if places is None:
                raise NeedsCover
        else:
            raise NeedsCover
        if 3 * abs(places) >= self.max_bits:
            raise CompileError("The rounding scale exceeds max_bits.")
        scale = 10 ** abs(places)
        a = self.lower(args[0])
        x = self.facts[a]
        if places < 0:
            self.bound(scale, 2 * x.d * scale)
            n, d = ((x.n + scale - 1) // scale) * scale, 1
            scale = -scale
        else:
            self.bound(2 * x.d)
            n, d = x.n * scale, scale

        def endpoint(q):
            return Fraction(*round_pair(op, q.numerator, q.denominator, scale))

        facts = Facts(endpoint(x.lo), endpoint(x.hi), n, d)
        return self.put(Step(op, a, scale), facts)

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
        elif op == "+" and self.unit_circle(args):
            result = self.constant(Fraction(1))
        elif (
            op in ("log", "ln")
            and len(args) == 1
            and args[0].op == "exp"
            and len(args[0].args) == 1
        ):
            result = self.lower(args[0].args[0])
        elif (
            op == "exp"
            and len(args) == 1
            and args[0].op in ("log", "ln")
            and len(args[0].args) == 1
        ):
            inner = args[0].args[0]
            result = self.lower(inner)
            self.positive(result, inner)
        elif op == "sqrt" and len(args) == 1 and (base := self.square_base(args[0])) is not None:
            result = self.lower(Term("abs", (base,)))
        elif (
            (base := self.square_base(term)) is not None
            and base.op == "sqrt"
            and len(base.args) == 1
        ):
            result = self.lower(base.args[0])
            if result not in self.nonnegative:
                raise CompileError(f'The square root needs require="{base.args[0]} >= 0".')
        elif op in ("+", "-", "*", "/"):
            result = self.binary(op, self.lower(args[0]), self.lower(args[1]), args[1])
        elif op == "^" and (k := integer_exponent(args[1])) is not None:
            result = self.power(self.lower(args[0]), k, term)
        elif op == "neg":
            result = self.negate(self.lower(args[0]))
        elif op in ("round", "ceil", "floor"):
            result = self.rounded(term)
        elif op == "abs" and len(args) == 1:
            a = self.lower(args[0])
            x = self.facts[a]
            result = self.put(Step(op, a), Facts(0, max(abs(x.lo), abs(x.hi)), x.n, x.d))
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

    def radicand(self, term):
        if term.op == "hypot" and term.args:
            indices = [self.lower(arg) for arg in term.args]
            index = self.binary("*", indices[0], indices[0])
            for a in indices[1:]:
                index = self.binary("+", index, self.binary("*", a, a))
        elif term.op == "sqrt" and len(term.args) == 1:
            index = self.lower(term.args[0])
        else:
            raise NeedsCover
        if index not in self.nonnegative:
            raise CompileError(
                f"The input to {term.op} may be negative. "
                f'Add require="{term.args[0]} >= 0" or narrow the range.'
            )
        return index

    def radical_comparison(self, term):
        left, right = term.args
        op = term.op
        if left.op not in ("sqrt", "hypot"):
            left, right = right, left
            op = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "!=": "!="}[op]
        a = self.radicand(left)
        if right.op in ("sqrt", "hypot"):
            return self.binary(op, a, self.radicand(right))
        b = self.lower(right)
        x, y = self.facts[a], self.facts[b]
        self.bound(x.n * y.d**2, y.n**2, y.n**2 * x.d)
        return self.put(Step("sqrt" + op, a, b), Facts(Fraction(0), Fraction(1), 1, 1))

    def finish(self, term: Term, output: Output):
        if output.kind in ("fixed", "f32", "f64") and term.op in ("hypot", "sqrt"):
            index = self.radicand(term)
            output = Output(output.kind, output.places, output.mode, square_root=True)
        else:
            try:
                index = self.lower(term)
            except NeedsCover:
                index = reduce_output(self, term, output)
        x = self.facts[index]
        if output.kind == "fixed":
            if output.square_root:
                scale = 10 ** (2 * output.places)
                # (2 floor(sqrt(p/d)) + 1)^2 d <= 6p + 3d.
                self.bound(scale, 6 * x.n * scale + 3 * x.d)
            else:
                scale = 10**output.places
                self.bound(scale, x.n * scale + 1, 2 * x.d)
        elif output.kind in ("f32", "f64"):
            fmt = BINARY32 if output.kind == "f32" else BINARY64
            # For a nonzero register n/d, 1/D <= |n/d| <= N. Zero takes
            # a separate path. Only reachable binades can require shifts.
            low, high = -(x.d - 1).bit_length(), max(1, x.n).bit_length() - 1
            if output.square_root:
                low, high = low // 2, high // 2
            left = max(0, fmt.fraction - max(fmt.emin, low))
            right = max(0, min(fmt.emax, high) - fmt.fraction)
            self.bound(fmt.sign_bit)
            if output.square_root:
                self.bound((6 * x.n << (2 * left)) + (3 * x.d << (2 * right)))
            else:
                self.bound(x.n << left, 2 * x.d << right)
        return index, output
