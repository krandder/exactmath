"""Build and replay application formulas with a certified per-call work budget."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field

from ._circuit import Circuit, NeedsCover
from ._cover import Cover
from ._formula import Evidence, formula
from ._runtime import (
    Bounds,
    CompileError,
    Input,
    InputError,
    Leaf,
    Output,
    Split,
    Step,
    _fixed,
    execute,
)
from .certificate import _object
from .parser import _COMPARE
from .real import _sign_recorder
from .rounding import Rounding

_FORMAT = "exactmath-plan-v1"


def _json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(record):
    return hashlib.sha256(_json(record).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Plan:
    """A checked formula. Build with compile(), or verify a saved plan with from_json()."""

    expression: str
    inputs: tuple[tuple[str, Input], ...]
    require: tuple[str, ...]
    bounds: Bounds
    _steps: tuple[Step, ...] = field(repr=False)
    _result: int = field(repr=False)
    _output: Output = field(repr=False)
    _tree: Split | Leaf | None = field(repr=False)
    _proofs: tuple[str, ...] = field(repr=False)
    _limits: tuple[int, int, int] = field(repr=False)

    def __call__(self, /, *args, **kwargs):
        if len(args) + len(kwargs) != len(self.inputs):
            names = ", ".join(name for name, _ in self.inputs)
            raise InputError(f"Expected {len(self.inputs)} inputs ({names}).")
        ticks = []
        for i, (name, spec) in enumerate(self.inputs):
            if i < len(args):
                value = args[i]
            elif name in kwargs:
                value = kwargs[name]
            else:
                raise InputError(f"Supply {name} exactly once.")
            ticks.append(spec.read(name, value))
        registers = execute(self._steps, tuple(ticks))
        tree = self._tree
        if tree is None:
            return self._output.emit(*registers[self._result])
        while isinstance(tree, Split):
            tree = tree.left if ticks[tree.axis] <= tree.cut else tree.right
        if tree.value is None:
            raise ArithmeticError("An excluded region passed its input checks.")
        return tree.value

    @property
    def grid_size(self) -> int:
        """Number of declared input tuples before applying the requirements."""
        return math.prod(spec.upper - spec.lower + 1 for _, spec in self.inputs)

    def check_budget(self, *, max_steps=None, max_bits=None, max_cases=None) -> None:
        """Reject a verified plan that exceeds a caller's own deployment limits."""
        for name, limit, actual in (
            ("max_steps", max_steps, self.bounds.max_steps),
            ("max_bits", max_bits, self.bounds.max_bits),
            ("max_cases", max_cases, self.bounds.cases),
        ):
            if limit is None:
                continue
            if type(limit) is not int or limit < 0:
                raise CompileError(f"{name} must be a nonnegative integer.")
            if actual > limit:
                unit = {"max_steps": "steps", "max_bits": "bits", "max_cases": "regions"}[name]
                raise CompileError(f"The plan needs {actual} {unit}, exceeding {name}={limit}.")

    def explain(self) -> str:
        b = self.bounds
        path = (
            f"Lookup in {b.cases} certified regions."
            if b.strategy == "partition"
            else "Straight-line integer arithmetic."
        )
        evidence = ""
        if b.proofs:
            evidence = f" Saved {b.proofs} sign proof{'s' if b.proofs != 1 else ''}."
        return (
            f"{path} At most {b.max_steps} plan steps and {b.max_bits}-bit integers "
            f"per call. No runtime proof search.{evidence}"
        )

    def to_json(self) -> str:
        """Export the input contract and proofs. No executable code is serialized."""
        record = {
            "format": _FORMAT,
            "expression": self.expression,
            "inputs": [
                [name, _fixed(s.lower, s.places), _fixed(s.upper, s.places), s.places]
                for name, s in self.inputs
            ],
            "require": self.require,
            "places": self._output.places if self._output.kind == "fixed" else None,
            "binary": self._output.kind if self._output.kind in ("f32", "f64") else None,
            "mode": self._output.mode.value,
            "limits": self._limits,
            "bounds": asdict(self.bounds),
            "proofs": [json.loads(p) for p in self._proofs],
        }
        return _json({**record, "sha256": _digest(record)})

    @classmethod
    def from_json(cls, text: str | bytes) -> Plan:
        """Rebuild the plan and verify the saved evidence without relation search.

        Treat the artifact like source code in size and trust. Its checksum
        detects accidental edits. It does not authenticate a sender.
        """
        try:
            obj = json.loads(text, object_pairs_hook=_object)
            if not isinstance(obj, dict) or obj.get("format") != _FORMAT:
                raise CompileError("Unsupported plan format.")
            sha = obj.pop("sha256")
            if sha != _digest(obj):
                raise CompileError("The saved plan checksum does not match.")
            inputs = {name: Input(lo, hi, places=places) for name, lo, hi, places in obj["inputs"]}
            evidence = Evidence(tuple(_json(d) for d in obj["proofs"]))
            plan = _build(
                obj["expression"],
                inputs,
                tuple(obj["require"]),
                obj["places"],
                obj["binary"],
                Rounding(obj["mode"]),
                tuple(obj["limits"]),
                evidence,
            )
            if plan.to_json() != _json({**obj, "sha256": sha}):
                raise CompileError("The saved plan does not match the verified bounds and proofs.")
            return plan
        except CompileError:
            raise
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            ArithmeticError,
            AttributeError,
            RecursionError,
        ) as exc:
            raise CompileError(f"Invalid saved plan. {exc}") from exc


def _build(expression, inputs, require, places, binary, mode, limits, evidence):
    max_bits, max_steps, max_cases = limits
    for name, limit in zip(("max_bits", "max_steps", "max_cases"), limits, strict=True):
        minimum = 0 if name == "max_cases" else 1
        if type(limit) is not int or limit < minimum:
            raise CompileError(f"{name} must be an integer of at least {minimum}.")
    if places is not None and (type(places) is not int or not 0 <= places <= 100_000):
        raise CompileError("Choose from 0 to 100,000 decimal places for a plan.")
    if binary not in (None, "f32", "f64") or binary is not None and places is not None:
        raise CompileError('Choose either places or binary="f32" or "f64".')
    for name, spec in inputs.items():
        if not isinstance(name, str) or name != name.lower() or type(spec) is not Input:
            raise CompileError("Use lowercase names and Input ranges, e.g. people=Input(1, 12).")
    term = formula(expression, inputs)
    guards = tuple(formula(s, inputs) for s in require)
    if term.op in _COMPARE:
        if binary is not None or places is not None:
            raise CompileError("A comparison returns True or False. Omit places and binary.")
        kind = "boolean"
    else:
        kind = binary or ("fixed" if places is not None else "fraction")
    output = Output(kind, places or 0, mode)
    circuit = Circuit(inputs, max_bits, max_steps)
    token = _sign_recorder.set(evidence)
    try:
        for text, guard in zip(require, guards, strict=True):
            circuit.guard(guard, text)
        prefix = tuple(circuit.steps)
        prefix_width = circuit.width
        try:
            index, output = circuit.finish(term, output)
            steps, tree = tuple(circuit.steps), None
            count, width, cases = len(steps) + 1, circuit.width, 0
            strategy = "arithmetic"
        except NeedsCover:
            if not max_cases:
                raise CompileError(
                    "Cannot certify this with arithmetic alone. "
                    "Increase max_cases above 0 to allow a partition."
                ) from None
            # Discard partial arithmetic. Only the input checks execute
            # before looking up a precomputed result.
            steps, index = prefix, -1
            cover = Cover(inputs, guards, steps, term, output, max_cases, max_steps, max_bits)
            tree = cover.build(tuple((s.lower, s.upper) for s in inputs.values()))
            count, width, cases = (
                len(steps) + cover.depth + 1,
                max(prefix_width, cover.width),
                cover.cases,
            )
            strategy = "partition"
        if count > max_steps:
            raise CompileError(f"This formula needs {count} plan steps. Increase max_steps.")
    finally:
        _sign_recorder.reset(token)
    bounds = Bounds(strategy, count, width, cases, len(evidence.proofs))
    return Plan(
        expression,
        tuple(inputs.items()),
        require,
        bounds,
        steps,
        index,
        output,
        tree,
        tuple(evidence.proofs),
        limits,
    )


def compile(
    expression: str,
    *,
    inputs: Mapping[str, Input] | None = None,
    places: int | None = None,
    binary: str | None = None,
    mode: Rounding = Rounding.NEAREST_EVEN,
    require: str | tuple[str, ...] = (),
    max_bits: int = 4096,
    max_steps: int = 256,
    max_cases: int = 256,
    **variables: Input,
) -> Plan:
    """Certify a formula for a declared input grid or raise CompileError.

    >>> total = compile("price * 1.075", price=Input(0, 1000, places=2), places=2)
    >>> total(price="19.99")
    '21.49'
    >>> share = compile("bill / people", bill=Input(0, 1000), people=Input(1, 12))
    >>> share(bill=10, people=3)
    Fraction(10, 3)

    Comparisons produce bool. Other formulas return Fraction by default,
    a string with places, or raw IEEE bits with binary="f32" or "f64".
    Requirements are checked before use. max_steps counts plan instructions,
    max_bits bounds arithmetic operands and max_cases limits proof regions.
    Set max_cases=0 to require an arithmetic plan. Building and checking a plan can be costly.
    """
    try:
        specs = dict(inputs or {})
        if specs.keys() & variables.keys():
            raise CompileError("Each input must be declared once.")
        specs.update(variables)
        checks = (require,) if isinstance(require, str) else tuple(require)
        return _build(
            expression,
            specs,
            checks,
            places,
            binary,
            Rounding(mode),
            (max_bits, max_steps, max_cases),
            Evidence(),
        )
    except CompileError:
        raise
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        raise CompileError(f"Cannot compile this formula. {exc}") from exc
