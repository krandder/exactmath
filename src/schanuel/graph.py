"""Immutable, shared expression DAG and its numerical semantics."""

from __future__ import annotations

import operator
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from threading import RLock
from weakref import WeakValueDictionary

from flint import arb, fmpz

from .algebraic import Algebraic
from .ball import Indeterminate, _arb, workprec
from .isolation import Bracket


@dataclass(frozen=True, slots=True, weakref_slot=True, eq=False, repr=False)
class Node:
    op: str
    args: tuple[Node, ...]
    data: Fraction | Algebraic | Bracket | int | None = None


_nodes: WeakValueDictionary[tuple, Node] = WeakValueDictionary()
_node_lock = RLock()


def node(op: str, *args: Node, data=None) -> Node:
    key = (op, args, data)
    with _node_lock:
        item = _nodes.get(key)
        if item is None:
            item = Node(op, args, data)
            _nodes[key] = item
        return item


def constant(q: Fraction | int) -> Node:
    return node("q", data=Fraction(q))


def scaled_rational(n: Node, radix: int) -> tuple[Fraction, int] | None:
    """Recognize q * radix**k without expanding the potentially huge power."""
    sign = 1
    if n.op == "neg":
        n, sign = n.args[0], -1
    factor = 1
    if n.op == "mul":
        a, b = n.args
        if a.op == "q":
            factor, n = a.data, b
        elif b.op == "q":
            factor, n = b.data, a
        else:
            return None
    direction = 1
    if n.op == "div" and n.args[0].op == "q":
        factor *= n.args[0].data
        n, direction = n.args[1], -1
    if n.op == "pow" and n.args[0].op == "q" and n.args[0].data == radix:
        return Fraction(sign * factor), direction * n.data
    return None


def ordered(root: Node, *others: Node) -> tuple[Node, ...]:
    """Iterative postorder, once per shared node, even for deep inputs."""
    seen = set()
    result = []
    stack = [(t, False) for t in reversed(others)] if others else []
    stack.append((root, False))
    while stack:
        n, done = stack.pop()
        if n in seen:
            continue
        if done:
            seen.add(n)
            result.append(n)
        else:
            stack.append((n, True))
            stack.extend((a, False) for a in reversed(n.args))
    return tuple(result)


_BINARY = {"add": operator.add, "mul": operator.mul, "div": operator.truediv}
_UNARY = {
    "exp": arb.exp,
    "log": arb.log,
    "atan": arb.atan,
    "sin": arb.sin,
    "cos": arb.cos,
    "neg": operator.neg,
}


def evaluate(nodes: tuple[Node, ...], bits: int) -> dict[Node, arb]:
    """Evaluate the validated DAG. Indeterminate means refine all inputs."""
    values = {}
    with workprec(bits):
        for n in nodes:
            op = n.op
            if op == "q":
                value = _arb(n.data)
            elif op == "alg":
                value = n.data._ball(bits).real
            elif op == "pi":
                value = arb.pi()
            elif op in _BINARY:
                a, b = n.args
                value = _BINARY[op](values[a], values[b])
            elif op == "root":
                v = values[n.args[0]]
                # The constructor has certified strict positivity here.
                if not (v > 0):
                    raise Indeterminate("radicand still overlaps zero")
                value = v.sqrt() if n.data == 2 else v.root(n.data)
            elif op == "polyroot":
                value = n.data.enclose([values[a] for a in n.args], bits)
            elif op == "pow":
                value = values[n.args[0]] ** n.data
            else:
                value = _UNARY[op](values[n.args[0]])
            if not value.is_finite():
                raise Indeterminate(f"{op} needs more precision")
            values[n] = value
    return values


def evaluated(nodes: tuple[Node, ...], bits: int) -> tuple[int, dict[Node, arb]]:
    while True:
        try:
            return bits, evaluate(nodes, bits)
        except Indeterminate:
            bits *= 2


class NonAlgebraicGraph(ValueError):
    """The optional algebraic evaluator cannot handle this graph cheaply."""


def _angle(n: Node, angles: dict[Node, Fraction]) -> Fraction | None:
    if n.op == "pi":
        return Fraction(1)
    if n.op == "neg" and n.args[0] in angles:
        return -angles[n.args[0]]
    if n.op == "mul":
        a, b = n.args
        if a in angles and b.op == "q":
            return angles[a] * b.data
        if b in angles and a.op == "q":
            return angles[b] * a.data
    if n.op == "add" and all(a in angles for a in n.args):
        return sum((angles[a] for a in n.args), start=Fraction(0))
    return None


def evaluate_algebraic(root: Node, *, limit: int | None = None) -> Algebraic:
    """Evaluate radicals and rational angles in the algebraic closure.

    The optional limit controls the cost of this shortcut. It never limits
    general tower decisions. Each bound is on a single elimination.
    """

    def budget(degree):
        if limit is not None and degree > limit:
            raise NonAlgebraicGraph("use the general tower for this elimination")

    values, angles = {}, {}
    for n in ordered(root):
        if (angle := _angle(n, angles)) is not None:
            angles[n] = angle
            continue
        if n.op in ("cos", "sin") and n.args[0] in angles:
            q = angles[n.args[0]]
            if n.op == "sin":
                q = Fraction(1, 2) - q
            budget((q / 2).denominator)
            v = Algebraic.cos_pi(q)
        elif any(a in angles for a in n.args):
            raise NonAlgebraicGraph("unpaired multiple of pi")
        elif n.op in ("q", "alg"):
            v = Algebraic(n.data)
        elif n.op in _BINARY:
            x, y = (values[a] for a in n.args)
            budget((len(x.polynomial) - 1) * (len(y.polynomial) - 1))
            v = _BINARY[n.op](x, y)
        elif n.op == "neg":
            v = -values[n.args[0]]
        elif n.op == "root":
            x = values[n.args[0]]
            budget(n.data * (len(x.polynomial) - 1))
            v = x.root(n.data)
        elif n.op == "pow":
            x = values[n.args[0]]
            budget((len(x.polynomial) - 1) ** 2)
            budget(n.data)
            v = x**n.data
        else:
            raise NonAlgebraicGraph("expression contains a transcendental operation")
        values[n] = v
    if root not in values:
        raise NonAlgebraicGraph("unpaired multiple of pi")
    return values[root]


@lru_cache(maxsize=256)
def algebraic_value(root: Node) -> Algebraic:
    return evaluate_algebraic(root)


def describe(root: Node) -> str:
    """Exact structural display. Name shared subexpressions to avoid blowup."""
    from collections import Counter

    nodes = ordered(root)
    refs = Counter(a for n in nodes for a in n.args)
    text = {}
    names = []
    infix = {"add": "+", "mul": "*", "div": "/"}
    for n in nodes:
        args = [text[a] for a in n.args]
        if n.op == "q":
            value = fmpz(n.data.numerator).str()
            if n.data.denominator != 1:
                value += "/" + fmpz(n.data.denominator).str()
        elif n.op == "alg":
            coefficients = ", ".join(fmpz(c).str() for c in n.data.polynomial)
            value = f"alg({n.data.index}, {coefficients})"
        elif n.op == "polyroot":
            value = f"alg({n.data.index}, {', '.join(args)})"
        elif n.op == "pi":
            value = "pi"
        elif n.op in infix:
            value = f"({args[0]} {infix[n.op]} {args[1]})"
        elif n.op == "neg":
            value = f"(-{args[0]})"
        elif n.op == "pow":
            value = f"({args[0]})**{n.data}"
        elif n.op == "root":
            value = f"root({args[0]}, {n.data})"
        else:
            value = f"{n.op}({args[0]})"
        if n.args and refs[n] > 1:
            name = f"v{len(names)}"
            names.append(f"{name} = {value}")
            value = name
        text[n] = value
    return "\n".join([*names, text[root]])
