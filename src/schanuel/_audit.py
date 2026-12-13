"""Check the resource and domain safety of a generated integer program.

This file can be run on its own with standard Python, even with -I -S.
It does not establish correspondence to source, the truth of a stored
answer or the correctness of the evaluator. Use Plan.from_json for replay.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, replace
from fractions import Fraction as Q
from itertools import product


class AuditError(ValueError):
    """The generated integer program failed a structural safety check."""


@dataclass(frozen=True, slots=True)
class InstructionAudit:
    operation: str
    bits: int
    sign: str


@dataclass(frozen=True, slots=True)
class ArithmeticAudit:
    """Bounds derived from the generated operations, including final conversions."""

    max_steps: int
    max_bits: int
    cases: int
    instructions: tuple[InstructionAudit, ...]


@dataclass(frozen=True, slots=True)
class _Range:
    lo: Q
    hi: Q
    numerator: int
    denominator: int
    scale: int | None = None
    excludes_zero: bool = False
    predicate: tuple | None = None

    @property
    def nonzero(self):
        return self.excludes_zero or self.lo > 0 or self.hi < 0

    @property
    def sign(self):
        if self.predicate:
            return "boolean"
        if self.lo == self.hi == 0:
            return "zero"
        if self.lo >= 0:
            return "positive" if self.nonzero else "nonnegative"
        if self.hi <= 0:
            return "negative" if self.nonzero else "nonpositive"
        return "nonzero" if self.nonzero else "unknown"


_RELATIONS = {"<", ">", "<=", ">=", "=", "!="}
_MODES = {"nearest-even", "nearest-away", "toward-positive", "toward-negative", "toward-zero"}


def _need(condition, reason):
    if not condition:
        raise AuditError(reason)


def _int(s):
    n = int(s, 16)
    _need(hex(n) == s, "An integer must have canonical hexadecimal encoding.")
    return n


def _decimal(s, places):
    _need(
        isinstance(s, str) and re.fullmatch(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?", s),
        "Invalid fixed decimal.",
    )
    before, point, after = s.removeprefix("-").partition(".")
    _need(len(after) == places and bool(point) == bool(places), "Wrong decimal precision.")
    digits = before + after
    # Read long decimals without changing the host integer conversion limit.
    n = 0
    for i in range(0, len(digits), 500):
        chunk = digits[i : i + 500]
        n = n * 10 ** len(chunk) + int(chunk)
    return -n if s.startswith("-") else n


def _grid(inputs):
    result, names = [], set()
    for name, lo, hi, p in inputs:
        _need(isinstance(name, str) and name not in names, "Duplicate input.")
        names.add(name)
        _need(type(p) is int and 0 <= p <= 100_000, "Invalid grid scale.")
        a, b = _decimal(lo, p), _decimal(hi, p)
        _need(a <= b, "Empty input grid.")
        result.append((a, b, 10**p))
    return result


def _clip(x, lo, hi, *, lower_open=False, upper_open=False, nonzero=False):
    exclude = x.nonzero or nonzero
    if x.scale:
        s = x.scale
        low = math.floor(s * lo) + 1 if lower_open else math.ceil(s * lo)
        high = math.ceil(s * hi) - 1 if upper_open else math.floor(s * hi)
        lo, hi = Q(low, s), Q(high, s)
    lo, hi = max(lo, x.lo), min(hi, x.hi)
    if exclude and x.scale:
        if lo == 0:
            lo = Q(1, x.scale)
        if hi == 0:
            hi = Q(-1, x.scale)
    _need(lo <= hi and not (lo == hi == 0 and exclude), "Inconsistent guard.")
    return replace(x, lo=lo, hi=hi, excludes_zero=exclude)


class _Checker:
    def __init__(self, grid, requirements, max_bits):
        self.max_bits = max_bits
        self.grid = grid
        self.requirements = requirements
        self.guards = 0
        self.values = []
        self.different = set()
        self.edges = {}
        self.differences = {}
        self.zero = None
        self.instructions = []
        self.width = 1
        self.local = 1

    def charge(self, *numbers):
        self.local = max(self.local, *(n.bit_length() for n in numbers))
        self.width = max(self.width, self.local)
        _need(self.width <= self.max_bits, f"Unproved max_bits bound. Program needs {self.width}.")

    def order(self, a, b):
        """Search actual guard edges for a weak or strict path from a to b."""
        if a == b:
            return 1
        pending = [(a, 1)]
        best = {}
        while pending:
            node, strength = pending.pop()
            if best.get(node, 0) >= strength:
                continue
            best[node] = strength
            for target, edge in self.edges.get(node, ()):
                pending.append((target, max(strength, edge)))
        return best.get(b, 0)

    def difference(self, x, a, b):
        forward, reverse = self.order(a, b), self.order(b, a)
        distinct = (a, b) in self.different or forward == 2 or reverse == 2
        if not forward and not reverse and not distinct:
            return x
        return _clip(x, Q(0) if forward else x.lo, Q(0) if reverse else x.hi, nonzero=distinct)

    def get(self, i, *, numeric=True):
        _need(type(i) is int and 0 <= i < len(self.values), "Register used before definition.")
        x = self.values[i]
        _need(x.predicate != ("guard",), "A guard produces no result.")
        _need(not numeric or x.predicate is None, "Predicate used as a number.")
        if not x.predicate:
            if self.zero is not None and self.edges:
                x = self.difference(x, i, self.zero)
            if i in self.differences:
                x = self.difference(x, *self.differences[i])
        return x

    def constrain(self, predicate):
        op, a, b = predicate
        _need(op in _RELATIONS, "A guard needs a rational comparison.")
        if op in ("<", "<="):
            op, a, b = (">" if op == "<" else ">="), b, a
        x, y = self.get(a), self.get(b)
        if op in ("!=", ">"):
            self.different.update(((a, b), (b, a)))
        if op == "!=":
            self.values[a] = _clip(x, x.lo, x.hi, nonzero=y.lo == y.hi == 0)
            self.values[b] = _clip(y, y.lo, y.hi, nonzero=x.lo == x.hi == 0)
            return
        self.edges.setdefault(a, []).append((b, 2 if op == ">" else 1))
        if op == "=":
            self.edges.setdefault(b, []).append((a, 1))
            self.values[a] = _clip(x, y.lo, y.hi)
            self.values[b] = _clip(y, x.lo, x.hi)
            return
        strict = op == ">"
        self.values[a] = _clip(x, y.lo, x.hi, lower_open=strict, nonzero=strict and y.lo == 0)
        self.values[b] = _clip(y, y.lo, x.hi, upper_open=strict, nonzero=strict and x.hi == 0)

    def instruction(self, op, a, b, message):
        i = len(self.values)
        _need(
            isinstance(message, str) and (bool(message) == (op == "guard")), "Invalid guard label."
        )
        if i < len(self.grid):
            _need(op == "input" and a == i, "Missing or misplaced grid input.")
            left, right, s = self.grid[i]
            _need(b == s, "Input scale differs from its grid.")
            return _Range(Q(left, s), Q(right, s), max(abs(left), abs(right)), s, s)
        if op == "constant":
            if a == 0:
                self.zero = i
            _need(b > 0, "Nonpositive constant denominator.")
            return _Range(Q(a, b), Q(a, b), abs(a), b, b)
        if op == "guard":
            condition = self.get(a, numeric=False).predicate
            _need(condition and b == 0, "Guard lacks a predicate.")
            _need(
                self.guards < len(self.requirements) and self.requirements[self.guards] == message,
                "Guard out of order.",
            )
            self.guards += 1
            self.constrain(condition)
            return _Range(Q(1), Q(1), 1, 1, predicate=("guard",))
        x = self.get(a)
        n, d = x.numerator, x.denominator
        if op in ("abs", "neg"):
            _need(b == 0, "Spurious unary operand.")
            lo, hi = (-x.hi, -x.lo) if op == "neg" else (Q(0), max(abs(x.lo), abs(x.hi)))
            return _Range(lo, hi, n, d, x.scale, x.nonzero)
        if op in ("ceil", "floor", "round"):
            _need(b != 0 and (op == "round" or b == 1), "Invalid intermediate rounding scale.")
            # Python's Fraction rounding supplies an independent ties-to-even rule.
            if b < 0:
                self.charge(2 * d * abs(b))

                def nearest(q):
                    return Q(round(q / abs(b)) * abs(b))

                return _Range(nearest(x.lo), nearest(x.hi), math.ceil(Q(n, abs(b))) * abs(b), 1, 1)
            self.charge(2 * d, n * b)
            quantize = {"ceil": math.ceil, "floor": math.floor, "round": round}[op]
            magnitude = math.ceil(Q(n * b, x.scale or 1))
            return _Range(Q(quantize(x.lo * b), b), Q(quantize(x.hi * b), b), magnitude, b, b)
        y = self.get(b)
        m, e = y.numerator, y.denominator
        if op in _RELATIONS or op in ("min", "max"):
            self.charge(n * e, m * d)
            if op in _RELATIONS:
                return _Range(Q(0), Q(1), 1, 1, predicate=(op, a, b))
            select = min if op == "min" else max
            return _Range(
                select(x.lo, y.lo),
                select(x.hi, y.hi),
                max(n, m),
                max(d, e),
                x.scale if x.scale == y.scale else None,
            )
        if op.startswith("sqrt") and op[4:] in _RELATIONS:
            _need(x.lo >= 0, "Unproved square root comparison.")
            self.charge(n * e * e, m * m * d)
            return _Range(Q(0), Q(1), 1, 1, predicate=(op, a, b))
        scale = x.scale * y.scale if x.scale and y.scale else None
        corners = product((x.lo, x.hi), (y.lo, y.hi))
        if op in ("+", "-", "add_same", "sub_same"):
            subtract = op in ("-", "sub_same")
            ends = [u - v if subtract else u + v for u, v in corners]
            if op.endswith("_same"):
                _need(x.scale is not None and x.scale == y.scale, "Denominators need not agree.")
                num, den, scale = n + m, x.scale, x.scale
            else:
                num, den = n * e + m * d, d * e
            x = _Range(min(ends), max(ends), num, den, scale)
            if subtract:
                self.differences[i] = (a, b)
                return self.difference(x, a, b)
            return x
        if op == "*":
            ends = [u * v for u, v in corners]
            lo = max(Q(0), min(ends)) if a == b else min(ends)
            return _Range(lo, max(ends), n * m, d * e, scale, x.nonzero and y.nonzero)
        _need(op == "/", "Unknown integer instruction.")
        _need(y.nonzero, "Division without a prior nonzero proof.")
        if y.lo <= 0 <= y.hi:
            lo, hi = Q(-n * e), Q(n * e)
        else:
            ends = [u / v for u, v in corners]
            lo, hi = min(ends), max(ends)
        return _Range(lo, hi, n * e, d * m, excludes_zero=x.nonzero)

    def run(self, steps):
        for op, a, b, message in steps:
            self.local = 1
            v = self.instruction(op, _int(a), _int(b), message)
            _need(v.lo <= v.hi and v.denominator > 0, "Invalid derived range.")
            self.charge(v.numerator, v.denominator)
            self.values.append(v)
            self.instructions.append(InstructionAudit(op, self.local, v.sign))
        _need(len(self.values) >= len(self.grid), "Missing input instructions.")
        _need(self.guards == len(self.requirements), "Missing guard.")

    def conversion(self, index, kind, p, root):
        x = self.get(index, numeric=kind != "boolean")
        n, d = x.numerator, x.denominator
        self.charge(n, d)
        _need(not root or x.lo >= 0, "Unproved nonnegative square root input.")
        if kind == "boolean":
            _need(x.predicate or x.lo == x.hi and x.lo in (0, 1), "Unproved Boolean result.")
        if kind == "fixed":
            factor = 10 ** (2 * p if root else p)
            self.charge(factor)
            if root:
                self.charge(6 * n * factor + 3 * d)
            else:
                self.charge(n * factor + 1, 2 * d)
        if kind in ("f32", "f64"):
            total, f, maximum = (32, 23, 127) if kind == "f32" else (64, 52, 1023)
            self.charge(1 << (total - 1))
            # A nonzero unreduced register has magnitude between 1/d and n.
            power = 2 if root else 1
            first = max(1 - maximum, (1 - (2 * d - 1).bit_length()) // power)
            last = min(maximum, (max(1, n).bit_length() - 1) // power)
            a = n << max(0, power * (f - first))
            b = d << max(0, power * (last - f))
            if root:
                self.charge(6 * a + 3 * b)
            else:
                self.charge(a, 2 * b)

    def tree(self, tree, kind, p):
        """Check disjoint, exhaustive tick splits, leaf encodings, width and depth."""
        count, depth = 0, 0
        pending = [(tree, self.grid, 0)]
        if kind == "fixed":
            self.charge(10**p)
        if kind in ("f32", "f64"):
            self.charge(1 << (int(kind[1:]) - 1))
        while pending:
            branch, box, level = pending.pop()
            _need(type(branch) is list and len(branch) in (1, 4), "Invalid lookup node.")
            if len(branch) == 4:
                axis, cut, left, right = branch
                _need(type(axis) is int and 0 <= axis < len(box), "Invalid lookup axis.")
                lo, hi, s = box[axis]
                cut = _int(cut)
                _need(lo <= cut < hi, "Lookup split outside its grid.")
                self.charge(cut)
                for child, sub in [(left, (lo, cut, s)), (right, (cut + 1, hi, s))]:
                    pending.append((child, box[:axis] + [sub] + box[axis + 1 :], level + 1))
                continue
            count += 1
            depth = max(depth, level)
            value = branch[0]
            if value is None:
                _need(self.guards > 0, "Excluded leaf without any guard.")
            elif kind == "fixed":
                self.charge(_decimal(value, p))
            elif kind == "fraction":
                num, den = map(_int, value)
                _need(den > 0, "Invalid stored denominator.")
                self.charge(num, den)
            elif kind == "boolean":
                _need(type(value) is bool, "Invalid stored Boolean.")
            else:
                code = _int(value)
                sign, infinity = (
                    (1 << 31, 0x7F800000) if kind == "f32" else (1 << 63, 0x7FF0000000000000)
                )
                _need(
                    0 <= code < 2 * sign and code % sign <= infinity,
                    "Invalid stored IEEE encoding.",
                )
        return count, depth


def check_program(record):
    """Derive costs from instructions alone. Input is an already decoded record."""
    program = record["program"]
    bounds = record["bounds"]
    requirements = record["require"]
    _need(type(requirements) in (list, tuple), "Missing requirements.")
    source = record["source"]
    _need(len(source["guards"]) == len(requirements), "Wrong number of requirements.")
    for guard, label in zip(source["guards"], requirements, strict=True):
        _need(type(guard) is int or guard == label, "Wrong requirement label.")
    _need(
        type(bounds["max_bits"]) is int and 1 <= bounds["max_bits"] <= record["limits"][0],
        "Invalid max_bits limit.",
    )
    _need(record["places"] is None or type(record["places"]) is int, "Invalid decimal precision.")
    _need(record["binary"] in (None, "f32", "f64"), "Invalid binary format.")
    checker = _Checker(_grid(record["inputs"]), requirements, bounds["max_bits"])
    checker.run(program["steps"])
    steps = len(checker.values)
    cases = trees = 0
    _need(program["outputs"], "Missing program results.")
    for output, (expected, _) in zip(program["outputs"], source["outputs"], strict=True):
        name, kind, p, mode, root, index, tree = output
        _need(
            name == expected and mode in _MODES and mode == record["mode"], "Wrong output contract."
        )
        _need(
            type(root) is bool and type(p) is int and 0 <= p <= 100_000, "Invalid output precision."
        )
        _need(type(index) is int, "Invalid output register.")
        _need(kind in ("fixed", "f32", "f64", "boolean", "fraction"), "Unknown conversion.")
        _need(not root or kind in ("fixed", "f32", "f64"), "Invalid square root output.")
        if kind == "fixed":
            _need(p == record["places"] and record["binary"] is None, "Wrong decimal conversion.")
        else:
            _need(p == 0, "Unexpected decimal places.")
            if kind != "boolean":
                _need(
                    record["places"] is None and (record["binary"] or "fraction") == kind,
                    "Wrong numeric conversion.",
                )
        checker.local = 1
        if tree is None:
            checker.conversion(index, kind, p, root)
        else:
            _need(index == -1 and not root, "Invalid lookup output.")
            count, depth = checker.tree(tree, kind, p)
            cases += count
            steps += depth
            trees += 1
        steps += 1
        checker.instructions.append(
            InstructionAudit(
                ("lookup " if tree is not None else "emit ") + (name or kind), checker.local, kind
            )
        )
    strategy = (
        "arithmetic" if not trees else "partition" if trees == len(program["outputs"]) else "mixed"
    )
    _need(bounds["strategy"] == strategy, "Incorrect program strategy.")
    for key, actual, limit in zip(
        ("max_bits", "max_steps", "cases"),
        (checker.width, steps, cases),
        record["limits"],
        strict=True,
    ):
        claimed = bounds[key]
        _need(
            type(claimed) is int and type(limit) is int and actual <= claimed <= limit,
            f"Unproved {key} bound. Program needs {actual}.",
        )
    return ArithmeticAudit(steps, checker.width, cases, tuple(checker.instructions))


def _object(pairs):
    obj = dict(pairs)
    _need(len(obj) == len(pairs), "Duplicate JSON key.")
    return obj


def audit_budget(
    text: str | bytes, *, max_steps=None, max_bits=None, max_cases=None
) -> ArithmeticAudit:
    """Check only the v2 integer program's safety and cost, without source replay."""
    try:
        record = json.loads(text, object_pairs_hook=_object)
        _need(
            isinstance(record, dict) and record.get("format") == "exactmath-plan-v2",
            "A version 2 plan is required for standalone checking.",
        )
        digest = record.pop("sha256")
        encoded = json.dumps(
            record, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
        _need(hashlib.sha256(encoded).hexdigest() == digest, "Invalid plan checksum.")
        for key, limit in (
            ("max_steps", max_steps),
            ("max_bits", max_bits),
            ("max_cases", max_cases),
        ):
            if limit is not None:
                _need(type(limit) is int and limit >= 0, f"{key} must be a nonnegative integer.")
                actual = record["bounds"]["cases" if key == "max_cases" else key]
                _need(actual <= limit, f"Declared budget exceeds {key}={limit}.")
        return check_program(record)
    except AuditError:
        raise
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        ArithmeticError,
        AttributeError,
        RecursionError,
    ) as exc:
        raise AuditError(f"Malformed program. {exc}") from exc


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    for item in ("max-steps", "max-bits", "max-cases"):
        parser.add_argument("--" + item, type=int)
    args = vars(parser.parse_args())
    try:
        result = audit_budget(args.pop("path").read_bytes(), **args)
    except (OSError, AuditError) as error:
        parser.exit(2, f"Arithmetic check failed. {error}\n")
    print(
        f"Arithmetic checked. {result.max_steps} steps, {result.max_bits} bits, "
        f"{result.cases} regions. Source and mathematical evidence require full replay."
    )
