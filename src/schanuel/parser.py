"""A small expression grammar. No Python evaluation or binary float literals."""

from __future__ import annotations

import math
import operator
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from difflib import get_close_matches

from . import real
from .complex import Complex, i
from .isolation import real_roots
from .real import DomainError, Real

Number = Real | Complex
_TOKEN = re.compile(
    r"(?P<number>(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[a-zA-Z][a-zA-Z0-9_]*|π)"
    r"|(?P<sup>⁻?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)"
    r"|(?P<op>\*\*|[<>=!]=|[-+*/^(),%°√<>=≤≥≠×÷−·])|(?P<space>\s+)"
)
_SUPER = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")
_ALIASES = {
    "π": "pi",
    "×": "*",
    "·": "*",
    "÷": "/",
    "−": "-",
    "≤": "<=",
    "≥": ">=",
    "≠": "!=",
    "==": "=",
}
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
        "ln": real.log,
        "abs": abs,
        "ceil": lambda x: Real(math.ceil(as_real(x))),
        "floor": lambda x: Real(math.floor(as_real(x))),
        "round": lambda x: Real(round(as_real(x))),
        "re": lambda x: Complex(x).real,
        "im": lambda x: Complex(x).imag,
        "arg": lambda x: Complex(x).arg(),
        "conj": lambda x: Complex(x).conjugate(),
    }
)
_FUNCTIONS = frozenset(_UNARY) | {"root", "complex", "alg", "min", "max", "hypot"}
_BINDING = {"+": 10, "-": 10, "*": 20, "/": 20, "^": 40, "**": 40, "°": 50, "%": 50}
_COMPARE = {
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def as_real(value: Number) -> Real:
    if isinstance(value, Real):
        return value
    if not value.imag.is_zero():
        raise DomainError("This answer is complex. Use re(...) or im(...) to select a component.")
    return value.real


def _integer(value: Number) -> int:
    q = as_real(value).rational
    if q is None or q.denominator != 1:
        raise ValueError("Use a whole number here, for example root(8, 3).")
    return q.numerator


def _call(name: str, args: list[Number]) -> Number:
    if name in _UNARY and len(args) == 1:
        return _UNARY[name](args[0])
    if name in ("min", "max") and args:
        return (min if name == "min" else max)(map(as_real, args))
    if name == "hypot" and args:
        return sum((as_real(x) ** 2 for x in args), start=Real(0)).sqrt()
    if name == "round" and len(args) == 2:
        return round(as_real(args[0]), _integer(args[1]))
    if name == "log" and len(args) == 2:
        return real.log(as_real(args[0]), as_real(args[1]))
    if name == "root" and len(args) == 2:
        return real.root(args[0], _integer(args[1]))
    if name == "complex" and len(args) == 2:
        return Complex(*(as_real(v) for v in args))
    if name == "alg" and len(args) >= 3:
        index = _integer(args[0])
        roots = real_roots(as_real(a) for a in args[1:])
        if not 0 <= index < len(roots):
            raise ValueError("real root index out of range")
        return roots[index][0]
    expected = {
        "root": "two arguments, as in root(8, 3)",
        "complex": "two arguments, as in complex(2, 3)",
        "alg": "a root index and polynomial coefficients",
        "log": "a number and an optional base, as in log(8, 2)",
        "round": "a number and optional decimal places, as in round(1.25, 1)",
        "min": "at least one number",
        "max": "at least one number",
        "hypot": "at least one length",
    }.get(name, "one argument")
    raise ValueError(f"{name} needs {expected}.")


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


@dataclass(frozen=True, slots=True)
class Comparison:
    left: Real
    op: str
    right: Real

    def truth(self, sign: int) -> bool:
        return _COMPARE[self.op](sign, 0)


class _Parser:
    # A formula compiler can build syntax nodes with the very same grammar.
    number = Real
    constants = _CONSTANTS
    negative = staticmethod(operator.neg)
    binary = staticmethod(_binary)
    function = staticmethod(_call)

    @staticmethod
    def bind(name, value):
        return value if isinstance(value, Complex) else Real(value)

    def __init__(self, text: str, ans: Real | None = None, variables: Mapping | None = None):
        self.text = text
        self.ans = ans
        self.variables = {}
        for key, value in (variables or {}).items():
            name = key.lower()
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                raise ValueError(f"Invalid calculator variable {key!r}.")
            if name in _FUNCTIONS or name in _CONSTANTS or name in ("ans", "of"):
                raise ValueError(f"{key!r} is a reserved calculator name.")
            if name in self.variables:
                raise ValueError(f"Duplicate variable {key!r}. Names ignore case.")
            self.variables[name] = self.bind(name, value)
        self.offset = 0
        self.kind, self.token = "", ""
        self.advance()

    def advance(self) -> None:
        self.previous, self.previous_kind = self.token, self.kind
        while self.offset < len(self.text):
            m = _TOKEN.match(self.text, self.offset)
            if m is None:
                raise ValueError(
                    f"Unexpected {self.text[self.offset]!r} at column {self.offset + 1}."
                )
            self.offset = m.end()
            if m.lastgroup != "space":
                text = m[0].lower()
                self.token, self.kind = _ALIASES.get(text, text), m.lastgroup
                return
        self.token, self.kind = "", "end"

    def take(self, token: str) -> None:
        if self.token != token:
            if not self.token and token == ")":
                raise ValueError("Missing a closing parenthesis ')'.")
            raise ValueError(f"expected {token!r}, got {self.token or 'end of input'!r}")
        self.advance()

    def expression(self, minimum: int = 0) -> Number:
        token, kind = self.token, self.kind
        self.advance()
        if kind == "number":
            lhs = self.number(token)
        elif token in ("+", "-"):
            value = self.expression(30)
            lhs = self.negative(value) if token == "-" else value
        elif token == "√":
            lhs = self.function("sqrt", [self.expression(45)])
        elif token == "(":
            lhs = self.expression()
            self.take(")")
        elif kind == "name" and token in _CONSTANTS:
            lhs = self.constants[token]
        elif kind == "name" and token in self.variables:
            lhs = self.variables[token]
        elif token == "ans":
            if self.ans is None:
                raise ValueError("Calculate a number first to use ans.")
            lhs = self.ans
        elif kind == "name":
            if token not in _FUNCTIONS:
                names = _FUNCTIONS | _CONSTANTS.keys() | self.variables.keys()
                choice = get_close_matches(token, sorted(names), n=1)
                hint = f" Did you mean {choice[0]}?" if choice else " Try sqrt(9) or pi."
                raise ValueError(f"Unknown name {token!r}.{hint}")
            if self.token != "(":
                raise ValueError(f"Put the input to {token} in parentheses, as in {token}(1).")
            self.take("(")
            args = []
            if self.token != ")":
                args.append(self.expression())
                while self.token == ",":
                    self.advance()
                    args.append(self.expression())
            self.take(")")
            lhs = self.function(token, args)
        elif not token:
            raise ValueError("Enter a number or expression here, such as 3 + 4.")
        else:
            raise ValueError(f"Expected a number or expression near {token!r}.")
        while True:
            if self.kind == "sup":
                if minimum > 50:
                    return lhs
                lhs = self.binary("^", lhs, self.number(self.token.translate(_SUPER)))
                self.advance()
                continue
            # Ordinary multiplication precedence. Adjacent numbers still
            # need an operator, avoiding silent acceptance of '1.2.3'.
            percent_of = self.previous == "%" and self.token == "of"
            implicit = (
                not percent_of
                and (
                    self.previous_kind in ("number", "sup")
                    or self.previous in (")", "°", "%")
                    or (self.previous in _CONSTANTS and (self.kind == "name" or self.token == "√"))
                )
                and (self.kind == "name" or self.token in ("(", "√"))
            )
            op = "*" if implicit or percent_of else self.token
            priority = _BINDING.get(op, -1)
            if priority < minimum:
                return lhs
            if not implicit:
                self.advance()
            if op in ("°", "%"):
                if op == "°":
                    lhs = self.binary("*", lhs, self.constants["pi"])
                lhs = self.binary("/", lhs, self.number(180 if op == "°" else 100))
            else:
                rhs = self.expression(priority if op in ("^", "**") else priority + 1)
                lhs = self.binary(op, lhs, rhs)

    def finish(self):
        if self.token in _COMPARE:
            raise ValueError("Use one comparison at a time, for example 1/3 < 0.34.")
        if self.token == ")":
            raise ValueError("There is an extra closing parenthesis ')'.")
        if self.token:
            raise ValueError(f"Unexpected {self.token!r}. Check for a missing operator.")


def parse(text: str, **variables) -> Number:
    """Parse closed expressions, including exact decimal and scientific notation.

    Exponentiation (^ or **) is right associative. Multiplication after a
    number or closing parenthesis can be implicit, as in 2π or 2(3+4).
    Keyword arguments bind exact values, e.g. parse("pi * radius²", radius=3).
    A string variable is a numeric literal and cannot inject expression text.
    alg(j,c0,...,cn) selects the zero-based j-th distinct real root of the
    polynomial in ascending coefficient order.
    """
    parser = _Parser(text, variables=variables)
    value = parser.expression()
    parser.finish()
    return value


def query(
    text: str, *, ans: Real | None = None, variables: Mapping | None = None
) -> Real | Comparison:
    """Parse a real expression or a single real comparison."""
    parser = _Parser(text, ans, variables)
    x = as_real(parser.expression())
    if parser.token in _COMPARE:
        op = parser.token
        parser.advance()
        y = as_real(parser.expression())
        parser.finish()
        return Comparison(x, op, y)
    parser.finish()
    return x
