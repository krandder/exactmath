"""Immutable, shared expression DAG and its numerical semantics."""

from __future__ import annotations

import operator
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from threading import RLock
from weakref import WeakValueDictionary

from flint import arb

from .algebraic import Algebraic
from .ball import Indeterminate, _arb, workprec


@dataclass(frozen=True, slots=True, weakref_slot=True, eq=False, repr=False)
class Node:
    op: str
    args: tuple[Node, ...]
    data: Fraction | Algebraic | int | None = None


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


def ordered(root: Node) -> tuple[Node, ...]:
    """Iterative postorder, once per shared node, even for deep inputs."""
    seen = set()
    result = []
    stack = [(root, False)]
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


@lru_cache(maxsize=256)
def algebraic_value(root: Node) -> Algebraic:
    """Evaluate a purely algebraic graph in the exact algebraic closure."""
    values = {}
    for n in ordered(root):
        if n.op in ("q", "alg"):
            v = Algebraic(n.data)
        elif n.op in _BINARY:
            v = _BINARY[n.op](*(values[a] for a in n.args))
        elif n.op == "neg":
            v = -values[n.args[0]]
        elif n.op == "root":
            v = values[n.args[0]].root(n.data)
        elif n.op == "pow":
            v = values[n.args[0]] ** n.data
        else:
            raise ValueError("expression contains a transcendental operation")
        values[n] = v
    return values[root]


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
            value = str(n.data)
        elif n.op == "alg":
            value = f"algebraic({n.data.polynomial}, {n.data.index})"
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
