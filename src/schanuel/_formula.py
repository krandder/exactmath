"""Shared typed formula graphs and compile-time sign evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from threading import RLock
from typing import ClassVar
from weakref import WeakValueDictionary

from ._runtime import CompileError
from .complex import Complex
from .decision import Decision
from .graph import ordered
from .parser import _COMPARE, _CONSTANTS, _FUNCTIONS, _binary, _call, _Parser, as_real
from .real import Real

_ARITHMETIC = ("+", "-", "*", "/", "^")
_REAL_PROJECTIONS = {"re", "im", "arg", "abs", "ceil", "floor", "round", "min", "max", "hypot"}
_LITERAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True, slots=True, weakref_slot=True, eq=False, repr=False)
class Term:
    """Identity is structural equality for interned terms. Hashing is constant time."""

    op: str
    args: tuple[Term, ...]
    text: str
    closed: bool
    uses_complex: bool

    @property
    def predicate(self):
        return self.op in _COMPARE

    def needs_complex_evaluation(self):
        """Keep principal complex branches separate from real-only identities.

        Field operations on real-valued complex constants can still use the
        integer circuit. Projecting such a value before a logarithm, root or
        power could change the domain. Evaluate those expressions as written.
        """
        if self.closed or not self.uses_complex:
            return False
        checked = set()
        for t in ordered(self):
            if t.closed or not t.uses_complex:
                continue
            if t.op not in ("+", "-", "*", "/", "neg") and not t.predicate:
                return True
            for arg in t.args:
                if arg.closed and arg.uses_complex and arg not in checked:
                    value = arg.evaluate({})
                    if isinstance(value, Complex) and not value.imag.is_zero():
                        return True
                    checked.add(arg)
        return False

    def __str__(self):
        definitions, names = self.describe((self,))
        return ", ".join([*definitions, names[self]])

    @staticmethod
    def describe(roots):
        # Name reused intermediates. Display size stays linear in the graph.
        nodes = ordered(*roots)
        uses = {}
        for t in roots:
            uses[t] = uses.get(t, 0) + 1
        for t in nodes:
            for arg in t.args:
                uses[arg] = uses.get(arg, 0) + 1
        names, definitions = {}, []
        for t in nodes:
            args = [names[a] for a in t.args]
            if t.text:
                value = t.text
                if t.op == "number" and value.startswith(("-", "+")):
                    value = f"({value})"
            elif t.op == "^" and args[1] == "2":
                value = f"({args[0]}^2)"
            elif t.op in _ARITHMETIC:
                value = f"({args[0]} {t.op} {args[1]})"
            elif t.predicate:
                value = f"{args[0]} {t.op} {args[1]}"
            elif t.op == "neg":
                value = f"(-{args[0]})"
            else:
                value = f"{t.op}({', '.join(args)})"
            if t.args and uses.get(t, 0) > 1:
                name = f"@{len(definitions) + 1}"
                definitions.append(f"{name} = {value}")
                value = name
            names[t] = value
        return definitions, names

    def evaluate(self, values):
        results = {}
        for t in ordered(self):
            args = [results[a] for a in t.args]
            if t.op == "input":
                result = Real(values[t.text])
            elif t.op == "number":
                result = Real(t.text)
            elif t.op == "constant":
                result = _CONSTANTS[t.text]
            elif t.predicate:
                result = _COMPARE[t.op](as_real(args[0]), as_real(args[1]))
            elif t.op in _ARITHMETIC:
                result = _binary(t.op, *args)
            elif t.op == "neg":
                result = -args[0]
            else:
                result = _call(t.op, args)
            results[t] = result
        return results[self]


_terms: WeakValueDictionary[tuple, Term] = WeakValueDictionary()
_lock = RLock()


def make(op: str, args: tuple[Term, ...] = (), text: str = "") -> Term:
    key = op, args, text
    with _lock:
        t = _terms.get(key)
        if t is None:
            if any(a.predicate for a in args):
                raise CompileError("A comparison must be a whole result or an input requirement.")
            closed = op != "input" and all(a.closed for a in args)
            uses_complex = (
                op in ("complex", "conj")
                or (op == "constant" and text == "i")
                or any(a.uses_complex for a in args)
            )
            if closed and op in _REAL_PROJECTIONS:
                uses_complex = False
            t = Term(op, args, text, closed, uses_complex)
            _terms[key] = t
        return t


class _FormulaParser(_Parser):
    constants: ClassVar = {name: make("constant", text=name) for name in _CONSTANTS}

    @staticmethod
    def bind(name, value):
        return make("input", text=name)

    @staticmethod
    def number(value):
        return make("number", text=str(value))

    @staticmethod
    def negative(value):
        return make("neg", (value,))

    @staticmethod
    def binary(op, a, b):
        return make("^" if op == "**" else op, (a, b))

    @staticmethod
    def function(name, args):
        return make(name, tuple(args))


def formula(text, inputs) -> Term:
    if not isinstance(text, str):
        raise CompileError("Supply a formula as text.")
    parser = _FormulaParser(text, variables=inputs)
    left = parser.expression()
    if parser.token in _COMPARE:
        op = parser.token
        parser.advance()
        left = make(op, (left, parser.expression()))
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


def encode_source(outputs, checks):
    """Text stays verbatim. Python terms use indices into a postorder table."""
    nodes, refs = [], {}
    roots = [t for _, t in outputs if isinstance(t, Term)]
    roots.extend(t for t in checks if isinstance(t, Term))
    if roots:
        for t in ordered(*roots):
            refs[t] = len(nodes)
            nodes.append([t.op, t.text, [refs[a] for a in t.args]])

    def reference(root):
        if isinstance(root, str):
            return root
        if not isinstance(root, Term):
            raise CompileError("Supply a formula as text.")
        return refs[root]

    return {
        "outputs": [[name, reference(t)] for name, t in outputs],
        "guards": [reference(t) for t in checks],
        "nodes": nodes,
    }


def decode_source(source, inputs):
    """Read a data-only graph. Never evaluate a Python expression on import."""
    nodes = []
    _FormulaParser("", variables=inputs)  # same name checks for both front ends

    def read(index):
        if type(index) is not int or not 0 <= index < len(nodes):
            raise CompileError("A formula edge must refer to an earlier node.")
        return nodes[index]

    for op, text, children in source["nodes"]:
        args = tuple(read(i) for i in children)
        if not isinstance(op, str) or not isinstance(text, str):
            raise CompileError("Invalid formula node.")
        if op in ("input", "number", "constant"):
            valid = not args and (
                (op == "input" and text in inputs)
                or (op == "number" and _LITERAL.fullmatch(text))
                or (op == "constant" and text in _CONSTANTS)
            )
        elif op in _ARITHMETIC or op in _COMPARE:
            valid = not text and len(args) == 2
        elif op in _FUNCTIONS or op == "neg":
            if op in ("min", "max", "hypot"):
                valid = len(args) >= 1
            elif op == "alg":
                valid = len(args) >= 3
            elif op in ("round", "log"):
                valid = len(args) in (1, 2)
            else:
                valid = len(args) == (2 if op in ("root", "complex") else 1)
            valid = valid and not text
        else:
            valid = False
        if not valid:
            raise CompileError(f"Invalid formula node for {op!r}.")
        nodes.append(make(op, args, text))

    def resolve(ref):
        return ref if isinstance(ref, str) else read(ref)

    outputs = tuple((name, resolve(ref)) for name, ref in source["outputs"])
    checks = tuple(resolve(ref) for ref in source["guards"])
    return outputs, checks
