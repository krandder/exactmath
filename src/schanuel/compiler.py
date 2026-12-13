"""Build and replay application formulas with a certified per-call work budget."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace

from ._audit import ArithmeticAudit, AuditError, check_program
from ._circuit import Circuit, NeedsCover, compact
from ._cover import Cover
from ._formula import Evidence, Term, decode_source, encode_source, formula
from ._runtime import (
    Bounds,
    CompileError,
    Diagnostic,
    Input,
    InputError,
    Output,
    Result,
    Step,
    _fixed,
    program_record,
)
from ._specialize import specialize
from .certificate import _object
from .parser import as_real
from .real import DomainError, _sign_recorder
from .rounding import Rounding

_FORMAT = "exactmath-plan-v2"
_LEGACY = "exactmath-plan-v1"


def _json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(record):
    return hashlib.sha256(_json(record).encode()).hexdigest()


def _budget(bounds, max_steps, max_bits, max_cases):
    for name, limit, actual in (
        ("max_steps", max_steps, bounds.max_steps),
        ("max_bits", max_bits, bounds.max_bits),
        ("max_cases", max_cases, bounds.cases),
    ):
        if limit is None:
            continue
        if type(limit) is not int or limit < 0:
            raise CompileError(f"{name} must be a nonnegative integer.")
        if actual > limit:
            unit = {"max_steps": "steps", "max_bits": "bits", "max_cases": "regions"}[name]
            raise CompileError(
                f"The plan needs {actual} {unit}, exceeding {name}={limit}.",
                code="budget",
                setting=name,
                needed=actual,
            )


@dataclass(frozen=True, slots=True)
class Plan:
    """A checked formula. Build with compile(), or verify a saved plan with from_json()."""

    expression: str
    inputs: tuple[tuple[str, Input], ...]
    require: tuple[str, ...]
    bounds: Bounds
    _steps: tuple[Step, ...] = field(repr=False)
    _results: tuple[Result, ...] = field(repr=False)
    _source: str = field(repr=False)
    _settings: tuple[int | None, str | None, Rounding] = field(repr=False)
    _proofs: tuple[str, ...] = field(repr=False)
    _limits: tuple[int, int, int] = field(repr=False)
    _legacy: bool = field(repr=False, default=False)
    _evaluate: Callable = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        self.audit()
        object.__setattr__(self, "_evaluate", specialize(self._steps, self._results))

    @property
    def output_names(self) -> tuple[str, ...]:
        """Names in return order, or an empty tuple for a scalar plan."""
        return tuple(r.name for r in self._results if r.name is not None)

    @property
    def _output(self):
        return self._results[0].output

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
        return self._evaluate(ticks)

    def for_batch(
        self, max_rows: int, *, max_steps=None, max_bits=None, max_cases=None
    ) -> BatchPlan:
        """Check the total cost of a batch once, before accepting any rows."""
        batch = BatchPlan(self, max_rows)
        batch.check_budget(max_steps=max_steps, max_bits=max_bits, max_cases=max_cases)
        return batch

    def batch(self, rows, *, max_rows=None, max_steps=None):
        """Evaluate a sized collection, or supply max_rows for a streaming input."""
        if max_rows is None:
            try:
                max_rows = len(rows)
            except TypeError:
                raise InputError("Supply max_rows for a stream of rows.") from None
        return self.for_batch(max_rows, max_steps=max_steps)(rows)

    @property
    def grid_size(self) -> int:
        """Number of declared input tuples before applying the requirements."""
        return math.prod(spec.upper - spec.lower + 1 for _, spec in self.inputs)

    def check_budget(self, *, max_steps=None, max_bits=None, max_cases=None) -> None:
        """Reject a verified plan that exceeds a caller's own deployment limits."""
        _budget(self.bounds, max_steps, max_bits, max_cases)

    def explain(self, *, details=False) -> str:
        """Describe the bound and optionally show the checked instructions."""
        b = self.bounds
        path = {
            "arithmetic": "Straight-line integer arithmetic.",
            "partition": f"Lookup in {b.cases} certified regions.",
            "mixed": f"Integer arithmetic and lookup in {b.cases} certified regions.",
        }[b.strategy]
        evidence = ""
        if b.proofs:
            evidence = f" Saved {b.proofs} sign proof{'s' if b.proofs != 1 else ''}."
        if self.output_names:
            path += f" Shared inputs for {', '.join(self.output_names)}."
        summary = (
            f"{path} At most {b.max_steps} plan steps and {b.max_bits}-bit integers "
            f"per call. No runtime proof search.{evidence}"
        )
        if not details:
            return summary
        lines = [summary, "Checked instructions and temporary integer widths"]
        for i, row in enumerate(self.audit().instructions):
            label = self._label(i, row.operation)
            unit = "bit" if row.bits == 1 else "bits"
            lines.append(f"  #{i + 1:<3}  {label:<26}  {row.bits:>5} {unit:<4}   {row.sign}")
        return "\n".join(lines)

    def _label(self, i, op):
        if i >= len(self._steps):
            result = self._results[i - len(self._steps)]
            if result.tree is not None:
                return op
            prefix = "√" if result.output.square_root else ""
            return f"{op} from {prefix}#{result.index + 1}"
        step = self._steps[i]
        a, b = step.a, step.b
        if op == "input":
            return "input " + self.inputs[a][0]
        if op == "constant":
            if max(a.bit_length(), b.bit_length()) > 48:
                return op
            return f"constant {a}" if b == 1 else f"constant {a}/{b}"
        if op == "guard":
            return "guard " + step.message
        if op == "round":
            digits = len(_fixed(abs(b), 0)) - 1
            if b < 0:
                unit = str(-b) if digits <= 12 else f"10^{digits}"
                return f"round #{a + 1} to nearest {unit}"
            return f"round #{a + 1} to {digits} {'place' if digits == 1 else 'places'}"
        if op in ("neg", "abs", "floor", "ceil"):
            return f"{op} #{a + 1}"
        if op in ("min", "max"):
            return f"{op}(#{a + 1}, #{b + 1})"
        left = "√" if op.startswith("sqrt") else ""
        token = {"add_same": "+", "sub_same": "-"}.get(op, op.removeprefix("sqrt"))
        return f"{left}#{a + 1} {token} #{b + 1}"

    def _record(self, *, include_proofs=True):
        places, binary, mode = self._settings
        record = {
            "format": _LEGACY if self._legacy else _FORMAT,
            "inputs": [
                [name, _fixed(s.lower, s.places), _fixed(s.upper, s.places), s.places]
                for name, s in self.inputs
            ],
            "places": places,
            "binary": binary,
            "mode": mode.value,
            "limits": self._limits,
            "bounds": asdict(self.bounds),
            "proofs": [json.loads(p) for p in self._proofs] if include_proofs else [],
        }
        if self._legacy:
            record.update(expression=self.expression, require=self.require)
        else:
            record["source"] = json.loads(self._source)
            record["require"] = self.require
            record["program"] = program_record(self._steps, self._results)
        return record

    def audit(self) -> ArithmeticAudit:
        """Recheck generated arithmetic independently of source analysis and proof replay."""
        record = self._record(include_proofs=False)
        if self._legacy:
            record["source"] = json.loads(self._source)
            record["program"] = program_record(self._steps, self._results)
        try:
            return check_program(record)
        except AuditError as exc:
            raise CompileError(
                f"Generated arithmetic failed verification. {exc}", code="audit"
            ) from exc

    def to_json(self) -> str:
        """Export data and evidence. The file contains no executable code."""
        record = self._record()
        return _json({**record, "sha256": _digest(record)})

    @classmethod
    def from_json(cls, text: str | bytes) -> Plan:
        """Rebuild the plan and verify saved evidence without relation search.

        Treat artifacts like source code in size and trust. Checksums detect
        accidental edits. They do not authenticate a sender.
        """
        try:
            obj = json.loads(text, object_pairs_hook=_object)
            if not isinstance(obj, dict) or obj.get("format") not in (_FORMAT, _LEGACY):
                raise CompileError("Unsupported plan format.")
            sha = obj.pop("sha256")
            if sha != _digest(obj):
                raise CompileError("The saved plan checksum does not match.")
            inputs = {name: Input(lo, hi, places=places) for name, lo, hi, places in obj["inputs"]}
            evidence = Evidence(tuple(_json(d) for d in obj["proofs"]))
            legacy = obj["format"] == _LEGACY
            if legacy:
                outputs, checks = ((None, obj["expression"]),), tuple(obj["require"])
            else:
                outputs, checks = decode_source(obj["source"], inputs)
            plan = _build(
                outputs,
                inputs,
                checks,
                obj["places"],
                obj["binary"],
                Rounding(obj["mode"]),
                tuple(obj["limits"]),
                evidence,
                legacy=legacy,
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


@dataclass(frozen=True, slots=True)
class BatchPlan:
    """A reusable bound on a whole call. Shared proofs and trees count once."""

    plan: Plan
    max_rows: int

    def __post_init__(self):
        if type(self.max_rows) is not int or self.max_rows < 0:
            raise CompileError("max_rows must be a nonnegative integer.")

    @property
    def bounds(self) -> Bounds:
        scalar = self.plan.bounds
        return replace(scalar, max_steps=scalar.max_steps * self.max_rows)

    def check_budget(self, *, max_steps=None, max_bits=None, max_cases=None):
        _budget(self.bounds, max_steps, max_bits, max_cases)

    def __call__(self, rows):
        if isinstance(rows, (str, bytes, Mapping)):
            raise InputError("Supply a collection of rows, e.g. [(10, 3), (20, 4)].")
        try:
            iterator = iter(rows)
        except TypeError:
            raise InputError("Supply an iterable of rows.") from None
        plan = self.plan
        output = []
        for i, row in enumerate(iterator, start=1):
            try:
                if i > self.max_rows:
                    raise InputError(f"At most {self.max_rows} rows are allowed.")
                if isinstance(row, (list, tuple)):
                    value = plan(*row)
                elif isinstance(row, Mapping):
                    if any(not isinstance(k, str) for k in row):
                        raise InputError("Use input names as keys.")
                    value = plan(**row)
                elif len(plan.inputs) == 1:
                    value = plan(row)
                else:
                    raise InputError("Supply one tuple or dictionary per row.")
                output.append(value)
            except InputError as exc:
                raise InputError(str(exc), row=i) from exc
        return output


@dataclass(frozen=True, slots=True)
class Analysis:
    """A successful analysis contains the ready-to-use plan. A rejection has an issue."""

    plan: Plan | None
    issue: Diagnostic | None

    @property
    def ok(self) -> bool:
        return self.plan is not None

    def explain(self) -> str:
        return self.plan.explain() if self.plan is not None else str(self.issue)


def analyze(expression, **options) -> Analysis:
    """Try compilation and return a structured result, without repeating the build."""
    try:
        return Analysis(compile(expression, **options), None)
    except CompileError as exc:
        return Analysis(None, exc.diagnostic)


@contextmanager
def _location(name, term, circuit=None):
    try:
        yield
    except CompileError as exc:
        exc.locate(name, term)
        raise
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        message = f"Cannot compile this formula. {exc}"
        if circuit is not None and isinstance(exc, (DomainError, ZeroDivisionError)):
            example = circuit.witness()
            if example is not None and not term.closed:
                # A failed intermediate projection need not invalidate the
                # full expression. Only report an actual failing invocation.
                try:
                    result = term.evaluate(dict(example))
                    if type(result) is not bool:
                        as_real(result)
                except (DomainError, ZeroDivisionError) as failure:
                    message = f"Cannot compile this formula. {failure}"
                except (ValueError, TypeError, ArithmeticError, RecursionError):
                    example = None
                else:
                    example = None
            problem = CompileError(
                message, code="domain" if example is not None else "unproved", example=example
            )
        else:
            problem = CompileError(message)
        problem.locate(name, term)
        raise problem from exc


def _terms(outputs, inputs, require):
    if not outputs:
        raise CompileError("Supply at least one named output.")
    grouped = outputs[0][0] is not None
    seen = set()
    for name, _ in outputs:
        if grouped and (
            not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name)
        ):
            raise CompileError("Use simple names for every output, e.g. subtotal or sales_tax.")
        if name in seen or (not grouped and len(outputs) != 1):
            raise CompileError("Each output must have a unique name.")
        seen.add(name)
    source = encode_source(outputs, require)
    # Validate traced constants, input names and edges just as on a saved graph.
    if source["nodes"]:
        decode_source(source, inputs)

    def parse(t):
        return t if isinstance(t, Term) else formula(t, inputs)

    fields = []
    for name, t in outputs:
        with _location(name, t):
            fields.append((name, parse(t)))
    guards = tuple(parse(t) for t in require)
    if not grouped:
        expression = str(outputs[0][1])
    elif all(isinstance(t, str) for _, t in outputs):
        expression = "\n".join(f"{name} = {t}" for name, t in outputs)
    else:
        definitions, names = Term.describe(tuple(t for _, t in fields))
        expression = "\n".join([*definitions, *(f"{name} = {names[t]}" for name, t in fields)])
    return fields, guards, expression, _json(source)


def _build(outputs, inputs, require, places, binary, mode, limits, evidence, *, legacy=False):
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
    fields, guards, expression, source = _terms(outputs, inputs, require)
    if (binary is not None or places is not None) and all(t.predicate for _, t in fields):
        raise CompileError("A comparison returns True or False. Omit places and binary.")
    kind = binary or ("fixed" if places is not None else "fraction")
    circuit = Circuit(inputs, max_bits, max_steps, legacy=legacy)
    token = _sign_recorder.set(evidence)
    try:
        checks = tuple(map(str, require))
        for text, guard in zip(checks, guards, strict=True):
            with _location(None, guard, circuit):
                if not legacy and guard.needs_complex_evaluation():
                    raise CompileError(
                        "Use real rational arithmetic in input requirements.", code="unproved"
                    )
                circuit.guard(guard, text)
        prefix = tuple(circuit.steps)
        width = circuit.width
        depth = cases = 0
        results = []
        for name, term in fields:
            with _location(name, term, circuit):
                output = Output(
                    "boolean" if term.predicate else kind,
                    0 if term.predicate else places or 0,
                    mode,
                )
                complex_points = not legacy and term.needs_complex_evaluation()
                try:
                    if complex_points:
                        raise NeedsCover
                    index, output = circuit.finish(term, output)
                    results.append(Result(name, index, output))
                    width = max(width, circuit.width)
                except (NeedsCover, CompileError) as reason:
                    # A range that includes a singularity can be inconclusive
                    # on a discrete grid. A checked witness must never be ignored.
                    if isinstance(reason, CompileError) and (
                        reason.diagnostic.code != "unproved" or legacy or cases >= max_cases
                    ):
                        raise
                    if cases >= max_cases:
                        raise CompileError(
                            f"Cannot certify this with arithmetic alone within max_cases={max_cases}. "
                            "Increase max_cases to allow more regions.",
                            code="budget",
                            setting="max_cases",
                        ) from None
                    cover = Cover(
                        inputs,
                        guards,
                        prefix,
                        term,
                        output,
                        max_cases - cases,
                        max_steps,
                        max_bits,
                        legacy=legacy,
                        complex_points=complex_points,
                    )
                    tree = cover.build(tuple((s.lower, s.upper) for s in inputs.values()))
                    results.append(Result(name, -1, output, tree))
                    cases += cover.cases
                    depth += cover.depth
                    width = max(width, cover.width)
        if legacy:
            steps = prefix if cases else tuple(circuit.steps)
            results = tuple(results)
        else:
            steps, results = compact(circuit.steps, results)
        count = len(steps) + depth + len(results)
        if count > max_steps:
            raise CompileError(
                f"This formula needs {count} plan steps. Increase max_steps.",
                code="budget",
                setting="max_steps",
                needed=count,
            )
    finally:
        _sign_recorder.reset(token)
    strategy = (
        "arithmetic" if not cases else "partition" if all(r.tree for r in results) else "mixed"
    )
    bounds = Bounds(strategy, count, width, cases, len(evidence.proofs))
    plan = Plan(
        expression,
        tuple(inputs.items()),
        checks,
        bounds,
        steps,
        results,
        source,
        (places, binary, mode),
        tuple(evidence.proofs),
        limits,
        legacy,
    )
    return plan


def compile(
    expression: str | Mapping[str, str],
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
        if isinstance(expression, Mapping):
            outputs = tuple(expression.items())
            if any(name is None for name, _ in outputs):
                raise CompileError("Use a name for every output.")
        else:
            outputs = ((None, expression),)
        return _build(
            outputs,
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
