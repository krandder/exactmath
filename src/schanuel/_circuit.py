"""Build a straight-line rational program and prove bounds without sampling inputs."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import islice, product
from math import ceil, floor

from ._cuts import NeedsCover, reduce_output
from ._formula import Term, exact_constant, integer_exponent, make
from ._runtime import CompileError, Input, InputError, Output, Step, _fixed, execute, round_pair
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
    def __init__(self, inputs: dict[str, Input], max_bits: int, max_steps: int, *, legacy=False):
        self.legacy = legacy
        self.cache = {}
        self.linear = {}
        self.defined_terms = set()
        self.scales = []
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
        self.strict = set()
        self.constants = {}
        for axis, (name, spec) in enumerate(inputs.items()):
            size = max(abs(spec.lower), abs(spec.upper))
            self.registers[make("input", text=name)] = self.put(
                Step("input", axis, spec.scale),
                Facts(spec.minimum, spec.maximum, size, spec.scale),
            )

    def bound(self, *values):
        self.width = max(self.width, *(v.bit_length() for v in values))
        if self.width > self.max_bits:
            raise CompileError(
                f"The calculation needs up to {self.width} integer bits here. "
                f"Increase max_bits above {self.max_bits} or narrow the inputs.",
                code="budget",
                setting="max_bits",
                needed=self.width,
            )

    def put(self, step, facts):
        if not self.legacy and step.op != "guard":
            if step.op in ("+", "*", "add_same", "=", "!=") and step.a > step.b:
                step = replace(step, a=step.b, b=step.a)
            if step in self.cache:
                return self.cache[step]
        self.bound(facts.n, facts.d)
        if self.legacy and len(self.steps) >= self.max_steps:
            raise CompileError(
                f"This formula exceeds max_steps={self.max_steps}. "
                "Simplify the formula or increase max_steps."
            )
        index = len(self.steps)
        self.steps.append(step)
        self.facts.append(facts)
        self.cache[step] = index
        # A known common denominator permits an addition with no cross products.
        if step.op in ("input", "constant", "floor", "ceil", "round"):
            scale = facts.d
        elif step.op in ("abs", "neg", "add_same", "sub_same"):
            scale = self.scales[step.a]
        elif step.op in ("+", "-", "*", "min", "max"):
            left, right = self.scales[step.a], self.scales[step.b]
            if step.op in ("min", "max"):
                scale = left if left == right else None
            else:
                scale = left * right if left and right else None
        else:
            scale = None
        self.scales.append(scale)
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

    def witness(self, index=None, relation=None):
        """Probe boundedly for a real witness. A miss can never justify a plan."""
        options = []
        for spec in self.inputs.values():
            lo, hi = spec.lower, spec.upper
            trials = [0, lo, hi, 1, -1, (lo + hi) // 2]
            for q in islice(self.constants, 8):
                if spec.scale % q.denominator == 0:
                    trials.append(int(q * spec.scale))
            options.append(tuple(dict.fromkeys(x for x in trials if lo <= x <= hi)))
        for ticks in islice(product(*options), 128):
            try:
                registers = execute(self.steps, ticks)
            except InputError:
                continue
            if index is None or not _COMPARE[relation](registers[index][0], 0):
                return tuple(
                    (name, _fixed(value, spec.places))
                    for (name, spec), value in zip(self.inputs.items(), ticks, strict=True)
                )
        return None

    def domain_error(self, index, term, relation, message):
        example = self.witness(index, relation)
        text = str(term)
        suggestion = (
            f'Add require="{text} {relation} 0" or narrow the range.'
            if "@" not in text
            else "Check this intermediate in require or narrow the range."
        )
        if term.closed:
            suggestion = "Change the constant to satisfy the operation's domain."
        raise CompileError(
            message,
            code="domain" if example is not None else "unproved",
            example=example,
            expression=text,
            suggestion=suggestion,
        )

    def binary(self, op, a, b, denominator=None):
        x, y = self.facts[a], self.facts[b]
        if not self.legacy:
            # Both operands have already passed their domain checks.
            if op == "-" and a == b:
                return self.constant(Fraction(0))
            if op in ("+", "-") and y.lo == y.hi == 0:
                return a
            if op == "+" and x.lo == x.hi == 0:
                return b
            if op in ("*", "/") and y.lo == y.hi == 1:
                return a
            if op == "*" and x.lo == x.hi == 1:
                return b
            if op == "*" and (x.lo == x.hi == 0 or y.lo == y.hi == 0):
                return self.constant(Fraction(0))
            if op == "/" and a == b and b in self.nonzero:
                return self.constant(Fraction(1))
        instruction = op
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
            if not self.legacy and self.scales[a] and self.scales[a] == self.scales[b]:
                instruction = "add_same" if op == "+" else "sub_same"
                facts = Facts(lo, hi, x.n + y.n, self.scales[a])
            else:
                facts = Facts(lo, hi, x.n * y.d + y.n * x.d, x.d * y.d)
        elif op == "*":
            ends = (x.lo * y.lo, x.lo * y.hi, x.hi * y.lo, x.hi * y.hi)
            lo = max(0, min(ends)) if a == b else min(ends)
            facts = Facts(lo, max(ends), x.n * y.n, x.d * y.d)
        elif op == "/":
            if b not in self.nonzero:
                self.domain_error(
                    b, denominator, "!=", f"The denominator {denominator} may be zero."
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
        index = self.put(Step(instruction, a, b), facts)
        if op in ("*", "/") and a in self.nonzero and b in self.nonzero:
            self.nonzero.add(index)
        if op == "-":
            self._difference(index, a, b)
        return index

    def power(self, a, k, term):
        if k.bit_length() > self.max_steps:
            raise CompileError(
                "This power exceeds max_steps. Use a smaller exponent.",
                code="budget",
                setting="max_steps",
            )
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
            return self.binary("/", self.constant(Fraction(1)), result, term.args[0])
        return result

    def negate(self, index):
        x = self.facts[index]
        result = self.put(Step("neg", index), Facts(-x.hi, -x.lo, x.n, x.d))
        if index in self.nonzero:
            self.nonzero.add(result)
        return result

    def positive(self, index, term):
        if index not in self.nonnegative or index not in self.nonzero:
            self.domain_error(index, term, ">", "The logarithm needs a positive input.")

    def defined(self, term):
        """Prove a discarded subexpression is a defined real on the whole grid."""
        if term in self.defined_terms:
            return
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
        self.defined_terms.add(term)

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
            raise CompileError(
                "The rounding scale exceeds max_bits.", code="budget", setting="max_bits"
            )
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
            if not self.legacy and (den := self.scales[a]):
                self.bound(n)
                n = (n + den - 1) // den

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
            result = self.lower(make("abs", (base,)))
        elif (
            (base := self.square_base(term)) is not None
            and base.op == "sqrt"
            and len(base.args) == 1
        ):
            result = self.lower(base.args[0])
            if result not in self.nonnegative:
                self.domain_error(
                    result, base.args[0], ">=", "The square root input may be negative."
                )
        elif op in ("+", "-", "*", "/"):
            # Reassociate a+b+c when a prior guard already computed b+c.
            # Only exact rational registers can appear in this table.
            left, right = args
            if (
                not self.legacy
                and op in ("+", "*")
                and left.op == op
                and left not in self.registers
            ):
                a, b = left.args
                for pair in ((b, right), (right, b)):
                    known = make(op, pair)
                    if known in self.registers:
                        left, right = a, known
                        break
            result = self.binary(op, self.lower(left), self.lower(right), right)
        elif op == "^" and (k := integer_exponent(args[1])) is not None:
            result = self.power(self.lower(args[0]), k, term)
        elif op == "neg":
            result = self.negate(self.lower(args[0]))
        elif op in ("round", "ceil", "floor"):
            result = self.rounded(term)
        elif op == "abs" and len(args) == 1:
            a = self.lower(args[0])
            x = self.facts[a]
            if not self.legacy and a in self.nonnegative:
                result = a
            else:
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

    def _difference(self, index, a, b):
        if (a, b) in self.distinct or (a, b) in self.strict or (b, a) in self.strict:
            self.nonzero.add(index)
        if (a, b) in self.ordered:
            self.nonnegative.add(index)

    def _edge(self, a, b, strict):
        # The old order is transitively closed. Any new path factors as
        # an old prefix, the new edge, and an old suffix.
        above = {a} | {u for u, v in self.ordered if v == a}
        below = {b} | {v for u, v in self.ordered if u == b}
        stronger = {
            (u, v)
            for u, v in product(above, below)
            if strict or (u, a) in self.strict or (b, v) in self.strict
        }
        self.ordered.update(product(above, below))
        self.strict.update(stronger)

    def _relations(self, op, a, b, text):
        if op != "!=":
            self._edge(a, b, op == ">")
        if op == "=":
            self._edge(b, a, False)
        if any((i, j) in self.ordered and (j, i) in self.ordered for i, j in self.distinct):
            raise CompileError(f"No inputs can satisfy {text}.", code="empty", expression=text)
        # A later check can certify a previously computed difference.
        for index, step in enumerate(self.steps):
            if step.op in ("-", "sub_same"):
                self._difference(index, step.a, step.b)
        if (zero := self.constants.get(Fraction(0))) is not None:
            for u, v in self.ordered:
                if v == zero:
                    self.nonnegative.add(u)
                if (u, v) in self.strict and zero in (u, v):
                    self.nonzero.add(v if u == zero else u)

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
            raise CompileError(f"No inputs can satisfy {text}.", code="empty", expression=text)
        if op in (">", "!="):
            self.distinct.update(((a, b), (b, a)))
            if y.lo == y.hi == 0:
                self.nonzero.add(a)
            if x.lo == x.hi == 0:
                self.nonzero.add(b)
        if op in (">", ">=", "="):
            if self.legacy:
                self.ordered.add((a, b))
            if y.lo >= 0:
                self.nonnegative.add(a)
            if op == ">" and y.lo >= 0 or y.lo > 0:
                self.nonzero.add(a)
            if op == ">" and x.hi <= 0 or x.hi < 0:
                self.nonzero.add(b)

        if not self.legacy:
            self._relations(op, a, b, text)
            # Tighten subsequent uses only. A fixed denominator converts strict
            # inequalities to closed grid bounds, even for negative endpoints.
            if op in (">", ">=", "="):
                self._refine(a, y.lo, y.hi if op == "=" else x.hi, op == ">", False, text)
                self._refine(b, x.lo if op == "=" else y.lo, x.hi, False, op == ">", text)
            elif op == "!=":
                self._refine(a, x.lo, x.hi, False, False, text)
                self._refine(b, y.lo, y.hi, False, False, text)
            self._check_feasible(text)

    def _check_feasible(self, text):
        # New grid bounds can contradict a previous guard on a different register.
        empty = any(
            (i in self.nonzero and f.lo == f.hi == 0) or (i in self.nonnegative and f.hi < 0)
            for i, f in enumerate(self.facts)
        )
        for a, b in self.ordered | self.distinct:
            x, y = self.facts[a], self.facts[b]
            different = (a, b) in self.distinct or (a, b) in self.strict
            if (
                (a, b) in self.ordered
                and (x.hi < y.lo or different and x.hi == y.lo)
                or different
                and x.lo == x.hi == y.lo == y.hi
            ):
                empty = True
                break
        if empty:
            raise CompileError(f"No inputs can satisfy {text}.", code="empty", expression=text)

    def _refine(self, index, lo, hi, open_lo, open_hi, text):
        x = self.facts[index]
        if scale := self.scales[index]:
            left = floor(lo * scale) + 1 if open_lo else ceil(lo * scale)
            right = ceil(hi * scale) - 1 if open_hi else floor(hi * scale)
            lo, hi = Fraction(left, scale), Fraction(right, scale)
        lo, hi = max(lo, x.lo), min(hi, x.hi)
        if scale and index in self.nonzero:
            if lo == 0:
                lo = Fraction(1, scale)
            if hi == 0:
                hi = Fraction(-1, scale)
        if lo > hi or lo == hi == 0 and index in self.nonzero:
            raise CompileError(f"No inputs can satisfy {text}.", code="empty", expression=text)
        self.facts[index] = replace(x, lo=lo, hi=hi)
        if lo >= 0:
            self.nonnegative.add(index)
        if lo > 0 or hi < 0:
            self.nonzero.add(index)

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
            self.domain_error(index, term.args[0], ">=", f"The input to {term.op} may be negative.")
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


def compact(steps, results):
    """Drop speculative work after domain checking. Guards always remain live."""
    unary = {"abs", "neg", "ceil", "floor", "round", "guard"}
    sources = {"input", "constant"}
    live = {r.index for r in results if r.tree is None}
    for i in reversed(range(len(steps))):
        step = steps[i]
        if step.op in ("guard", "input"):
            live.add(i)
        if i in live and step.op not in sources:
            live.add(step.a)
            if step.op not in unary:
                live.add(step.b)
    mapped, program = {}, []
    for i, step in enumerate(steps):
        if i in live:
            if step.op not in sources:
                step = replace(
                    step, a=mapped[step.a], b=step.b if step.op in unary else mapped[step.b]
                )
            mapped[i] = len(program)
            program.append(step)
    return tuple(program), tuple(
        replace(r, index=mapped[r.index]) if r.tree is None else r for r in results
    )
