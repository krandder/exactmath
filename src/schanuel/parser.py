"""A small expression grammar. No Python evaluation or binary float literals."""

from __future__ import annotations

import re
from collections.abc import Callable

from . import real
from .complex import Complex, i
from .isolation import real_roots
from .real import DomainError, Real

Number = Real | Complex
_TOKEN = re.compile(
    r"(?P<number>(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[a-zA-Z][a-zA-Z0-9_]*)|(?P<op>\*\*|[-+*/^(),])|(?P<space>\s+)"
)
_CONSTANTS = {"pi": real.pi, "e": real.e, "i": i}
_UNARY: dict[str, Callable] = {
    name: getattr(real, name)
    for name in (
        "sin",
        "cos",
        "tan",
        "asin",
        "acos",
        "atan",
        "sinh",
        "cosh",
        "tanh",
        "sqrt",
        "log",
        "exp",
    )
}
_UNARY.update(
    {
        "abs": abs,
        "re": lambda x: Complex(x).real,
        "im": lambda x: Complex(x).imag,
        "arg": lambda x: Complex(x).arg(),
        "conj": lambda x: Complex(x).conjugate(),
    }
)
_BINDING = {"+": 10, "-": 10, "*": 20, "/": 20, "^": 40, "**": 40}


def as_real(value: Number) -> Real:
    if isinstance(value, Real):
        return value
    if not value.imag.is_zero():
        raise DomainError("nonreal result, use re(...) or im(...) to select a component")
    return value.real


def _integer(value: Number) -> int:
    q = as_real(value).rational
    if q is None or q.denominator != 1:
        raise ValueError("expected a literal integer argument")
    return q.numerator


def _call(name: str, args: list[Number]) -> Number:
    if name in _UNARY and len(args) == 1:
        return _UNARY[name](args[0])
    if name == "root" and len(args) == 2:
        return real.root(args[0], _integer(args[1]))
    if name == "complex" and len(args) == 2:
        return Complex(*(as_real(v) for v in args))
    if name == "alg" and len(args) >= 3:
        index = _integer(args[0])
        roots = real_roots(as_real(a) for a in args[1:])
        if not 0 <= index < len(roots):
            raise ValueError("real root index out of range")
        return Real(roots[index][0])
    raise ValueError(f"unknown function or wrong arity for {name!r}")


def _binary(op: str, a: Number, b: Number) -> Number:
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        return a / b
    if isinstance(a, Complex) or isinstance(b, Complex):
        if isinstance(b, Real) and b.rational is not None and b.rational.denominator == 1:
            return Complex(a) ** _integer(b)
        return Complex(a) ** b
    return a**b


class _Parser:
    def __init__(self, text: str):
        self.text = text
        self.offset = 0
        self.advance()

    def advance(self) -> None:
        while self.offset < len(self.text):
            m = _TOKEN.match(self.text, self.offset)
            if m is None:
                raise ValueError(f"unexpected character at column {self.offset + 1}")
            self.offset = m.end()
            if m.lastgroup != "space":
                self.token, self.kind = m[0], m.lastgroup
                return
        self.token, self.kind = "", "end"

    def take(self, token: str) -> None:
        if self.token != token:
            raise ValueError(f"expected {token!r}, got {self.token or 'end of input'!r}")
        self.advance()

    def expression(self, minimum: int = 0) -> Number:
        token, kind = self.token, self.kind
        self.advance()
        if kind == "number":
            lhs = Real(token)
        elif token in ("+", "-"):
            value = self.expression(30)
            lhs = -value if token == "-" else value
        elif token == "(":
            lhs = self.expression()
            self.take(")")
        elif kind == "name" and token in _CONSTANTS:
            lhs = _CONSTANTS[token]
        elif kind == "name":
            self.take("(")
            args = []
            if self.token != ")":
                args.append(self.expression())
                while self.token == ",":
                    self.advance()
                    args.append(self.expression())
            self.take(")")
            lhs = _call(token, args)
        else:
            raise ValueError(f"expected a number or expression near {token or 'end of input'!r}")
        while (priority := _BINDING.get(self.token, -1)) >= minimum:
            op = self.token
            self.advance()
            rhs = self.expression(priority if op in ("^", "**") else priority + 1)
            lhs = _binary(op, lhs, rhs)
        return lhs


def parse(text: str) -> Number:
    """Parse closed expressions, including exact decimal and scientific notation.

    Exponentiation (^ or **) is right associative. Multiplication is explicit.
    alg(j,c0,...,cn) selects the zero-based j-th distinct real root of the
    polynomial in ascending coefficient order.
    """
    parser = _Parser(text)
    value = parser.expression()
    if parser.token:
        raise ValueError(f"unexpected token {parser.token!r}")
    return value
