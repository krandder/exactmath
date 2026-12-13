"""Specialize a checked register program to straight-line Python integer operations.

Only internal register numbers and tokens from fixed tables enter the
templates. Constants, user strings and conversions are bound as data.
The generated function never parses a formula or dispatches opcodes.
"""

from __future__ import annotations

from types import CodeType, FunctionType

from ._runtime import InputError, round_pair

_COMPARE = {"=": "==", "!=": "!=", "<": "<", ">": ">", "<=": "<=", ">=": ">="}
_ADD = {"+": "+", "-": "-", "add_same": "+", "sub_same": "-"}


def specialize(steps, results):
    env = {
        "__builtins__": {},
        "GuardError": InputError,
        "ArithmeticError": ArithmeticError,
        "absolute": abs,
        "integer": int,
        "quantize": round_pair,
    }
    body = []
    for i, step in enumerate(steps):
        op, a, b = step.op, step.a, step.b
        target = f"n{i}, d{i}"
        if op == "input":
            env[f"scale{i}"] = b
            value = f"ticks[{a}], scale{i}"
        elif op == "constant":
            env[f"constant{i}"] = (a, b)
            value = f"constant{i}"
        elif op == "guard":
            env[f"reason{i}"] = f"Inputs must satisfy {step.message}."
            body.append(f"if not n{a}: raise GuardError(reason{i})")
            # A guard never supplies data to later arithmetic.
            continue
        elif op in ("round", "floor", "ceil"):
            env[f"mode{i}"] = op
            env[f"scale{i}"] = b
            value = f"quantize(mode{i}, n{a}, d{a}, scale{i})"
        elif op == "abs":
            value = f"absolute(n{a}), d{a}"
        elif op == "neg":
            value = f"-n{a}, d{a}"
        elif op in ("+", "-"):
            value = f"n{a} * d{b} {_ADD[op]} n{b} * d{a}, d{a} * d{b}"
        elif op in ("add_same", "sub_same"):
            value = f"n{a} {_ADD[op]} n{b}, d{a}"
        elif op == "*":
            value = f"n{a} * n{b}, d{a} * d{b}"
        elif op == "/":
            body.append(f"if not n{b}: raise ArithmeticError('Invalid compiled denominator.')")
            value = f"(n{a} * d{b}, d{a} * n{b}) if n{b} > 0 else (-n{a} * d{b}, -d{a} * n{b})"
        elif op in ("min", "max"):
            pick = "<" if op == "min" else ">="
            value = f"(n{a}, d{a}) if n{a} * d{b} {pick} n{b} * d{a} else (n{b}, d{b})"
        elif op in _COMPARE:
            value = f"integer(n{a} * d{b} {_COMPARE[op]} n{b} * d{a}), 1"
        elif op.startswith("sqrt"):
            cmp = _COMPARE[op[4:]]
            value = (
                f"integer(1 {cmp} 0 if n{b} < 0 else "
                f"n{a} * d{b} * d{b} {cmp} n{b} * n{b} * d{a}), 1"
            )
        else:
            raise ArithmeticError("Unknown checked instruction.")
        body.append(f"{target} = {value}")

    outputs = []
    for i, r in enumerate(results):
        if r.tree is None:
            env[f"emit{i}"] = r.output.emit
            value = f"emit{i}(n{r.index}, d{r.index})"
        else:
            env[f"lookup{i}"] = r.get
            value = f"lookup{i}((), ticks)"
        if r.name is not None:
            env[f"name{i}"] = r.name
            value = f"name{i}: {value}"
        outputs.append(value)
    expression = outputs[0] if results[0].name is None else "{" + ", ".join(outputs) + "}"
    body.append(f"return {expression}")
    # No serialized program text, names, literals or messages are interpolated.
    source = "def run(ticks):\n    " + "\n    ".join(body)
    module = compile(source, "<exactmath integer program>", "exec", dont_inherit=True)
    # Construct only the generated function, without running a module body.
    (code,) = (c for c in module.co_consts if isinstance(c, CodeType))
    return FunctionType(code, env)
