"""Parse once, retain input dependencies and record all nonrational sign proofs."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import ClassVar

from ._runtime import CompileError
from .decision import Decision
from .parser import _COMPARE, _CONSTANTS, _binary, _call, _Parser, as_real
from .real import Real


@dataclass(frozen=True, slots=True)
class Term:
    op: str
    args: tuple[Term, ...] = ()
    text: str = ""

    @property
    def closed(self):
        return self.op != "input" and all(a.closed for a in self.args)

    def __str__(self):
        if self.text:
            return self.text
        if self.op in ("+", "-", "*", "/", "^", *_COMPARE):
            return f"({self.args[0]} {self.op} {self.args[1]})"
        return f"{self.op}({', '.join(map(str, self.args))})"

    def evaluate(self, values):
        if self.op == "input":
            return Real(values[self.text])
        if self.op == "number":
            return Real(self.text)
        if self.op == "constant":
            return _CONSTANTS[self.text]
        args = [a.evaluate(values) for a in self.args]
        if self.op in _COMPARE:
            return _COMPARE[self.op](as_real(args[0]), as_real(args[1]))
        if self.op in ("+", "-", "*", "/", "^"):
            return _binary(self.op, *args)
        if self.op == "neg":
            return -args[0]
        return _call(self.op, args)


class _FormulaParser(_Parser):
    constants: ClassVar = {name: Term("constant", text=name) for name in _CONSTANTS}

    @staticmethod
    def bind(name, value):
        return Term("input", text=name)

    @staticmethod
    def number(value):
        return Term("number", text=str(value))

    @staticmethod
    def negative(value):
        return Term("neg", (value,))

    @staticmethod
    def binary(op, a, b):
        return Term("^" if op == "**" else op, (a, b))

    @staticmethod
    def function(name, args):
        return Term(name, tuple(args))


def formula(text, inputs) -> Term:
    if not isinstance(text, str):
        raise CompileError("Supply a formula as text.")
    parser = _FormulaParser(text, variables=inputs)
    left = parser.expression()
    if parser.token in _COMPARE:
        op = parser.token
        parser.advance()
        left = Term(op, (left, parser.expression()))
    parser.finish()
    return left


class Evidence:
    """Record or strictly replay the first use of each distinct expression node."""

    def __init__(self, saved: tuple[str, ...] | None = None):
        self.saved = saved
        self.proofs = []
        self.known = {}

    def __call__(self, x: Real) -> int:
        if x._node in self.known:
            return self.known[x._node]
        if self.saved is None:
            decision = x.decide()
            if not decision.verify(x):
                raise ArithmeticError("The compile-time proof failed verification.")
        else:
            index = len(self.proofs)
            if index >= len(self.saved):
                raise CompileError("Missing a sign proof in the saved plan.")
            decision = Decision.from_json(x, self.saved[index])
        self.proofs.append(decision.to_json())
        self.known[x._node] = decision.sign
        return decision.sign


def integer_exponent(term: Term) -> int | None:
    """Only an eager Real with a literal integer takes the integer power branch.

    Even a Complex exponent with zero imaginary part uses a logarithm and
    therefore excludes a zero base. A proof of equality to an integer does
    not grant the more permissive domain of the integer overload.
    """
    if not term.closed:
        return None
    exponent = term.evaluate({})
    q = exponent.rational if isinstance(exponent, Real) else None
    return q.numerator if q is not None and q.denominator == 1 else None


def exact_constant(term: Term) -> Fraction | None:
    """Propose a small rational, then require a certified exact equality."""
    x = as_real(term.evaluate({}))
    if x.rational is not None:
        return x.rational
    ball = x.enclose(96)
    if any(abs(t.exponent) > 4096 for t in (ball.lower, ball.upper)):
        return None
    proposal = ((ball.lo + ball.hi) / 2).limit_denominator(1_000_000)
    if ball.contains(proposal) and x == proposal:
        return proposal
    return None
