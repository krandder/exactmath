"""Compile, check and run application formulas in a build or on the command line."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from flint import fmpz

from .certificate import _object
from .compiler import CompileError, Input, Plan, compile
from .rounding import Rounding


def _parser(prog, command):
    descriptions = {
        "compile": "Check a formula for every allowed input and write its JSON plan to stdout.",
        "check": "Rebuild a saved plan, verify its evidence and check your deployment budget.",
        "run": "Verify a saved plan and calculate one row or a JSON array of rows.",
    }
    examples = {
        "compile": f"{prog} compile 'price * 1.075' --input price 0 1000 2 --places 2 > price.json",
        "check": f"{prog} check price.json --max-steps 8 --max-bits 64",
        "run": f"{prog} run price.json price=19.99",
    }
    parser = argparse.ArgumentParser(
        prog=f"{prog} {command}",
        description=descriptions[command],
        epilog=examples[command],
        allow_abbrev=False,
    )
    if command == "compile":
        parser.add_argument("expression", nargs="?", help="formula in the calculator language")
        parser.add_argument(
            "--output",
            action="append",
            default=[],
            metavar="NAME=FORMULA",
            help="name an output, repeat to share work across results",
        )
        parser.add_argument(
            "--input",
            dest="inputs",
            action="append",
            nargs=4,
            default=[],
            metavar=("NAME", "MIN", "MAX", "PLACES"),
            help="inclusive range, use 0 places for integers",
        )
        parser.add_argument(
            "--require", action="append", default=[], help="checked input comparison"
        )
        outputs = parser.add_mutually_exclusive_group()
        outputs.add_argument("--places", type=int, help="decimal places in the answer")
        outputs.add_argument("--binary", choices=("f32", "f64"), help="return IEEE bits")
        parser.add_argument("--mode", choices=[m.value for m in Rounding], default="nearest-even")
    else:
        parser.add_argument("path", help="saved JSON plan, or - for stdin")
        parser.add_argument(
            "--max-rows", type=int, help="check the total budget for a batch of this many rows"
        )
        if command == "run":
            parser.add_argument("values", nargs="*", metavar="NAME=VALUE")
            parser.add_argument(
                "--batch",
                metavar="FILE",
                help="read a JSON array of rows from FILE, or - for stdin",
            )
        else:
            parser.add_argument(
                "--details", action="store_true", help="show individual checked instructions"
            )
    for key, help_text in (
        ("max-steps", "maximum plan instructions per call or batch"),
        ("max-bits", "maximum integer width in bits"),
        ("max-cases", "maximum number of lookup regions"),
    ):
        parser.add_argument("--" + key, type=int, help=help_text)
    parser.add_argument(
        "--timeout",
        type=float,
        metavar="SECONDS",
        help="run in a child process and stop it if this time elapses",
    )
    return parser


def _execute(request):
    command = request["command"]
    limits = {
        k: request[k] for k in ("max_bits", "max_cases", "max_steps") if request.get(k) is not None
    }
    if command == "compile":
        specs = {}
        for name, lo, hi, places in request["inputs"]:
            if name in specs:
                raise CompileError(f"Declare {name} only once.")
            try:
                specs[name] = Input(lo, hi, places=int(places))
            except ValueError as exc:
                raise CompileError(f"Invalid input range for {name}. {exc}") from exc
        expression = request["expression"]
        if request["output"]:
            if expression is not None:
                raise CompileError("Use either a single formula or named --output entries.")
            expression = {}
            for field in request["output"]:
                name, sep, value = field.partition("=")
                if not sep or not name or name in expression:
                    raise CompileError("Supply each --output once as NAME=FORMULA.")
                expression[name] = value
        if expression is None:
            raise CompileError("Supply a formula or use --output NAME=FORMULA.")
        plan = compile(
            expression,
            inputs=specs,
            require=request["require"],
            places=request["places"],
            binary=request["binary"],
            mode=Rounding(request["mode"]),
            **limits,
        )
        return plan.to_json()
    plan = Plan.from_json(request["source"])
    cap = request["max_rows"]
    if command == "check":
        target = plan if cap is None else plan.for_batch(cap)
        target.check_budget(**limits)
        rows = (
            ["Verified formulas", *("  " + line for line in plan.expression.splitlines())]
            if plan.output_names
            else [f"Verified {plan.expression}"]
        )
        rows.extend(f"  {name} in {spec!r}" for name, spec in plan.inputs)
        rows.extend(f"  Require {condition}" for condition in plan.require)
        for result in plan._results:
            out = result.output
            kind = f"{out.places} decimal places" if out.kind == "fixed" else out.kind
            if out.kind in ("fixed", "f32", "f64"):
                kind += f" ({out.mode.value})"
            rows.append(f"  {result.name or 'Output'} in {kind}")
        rows.append(plan.explain(details=request["details"]))
        if cap is not None:
            rows.append(f"At most {target.bounds.max_steps} plan steps for {cap} rows.")
        return "\n".join(rows)
    if "rows" in request:
        if request["values"]:
            raise CompileError("Supply either --batch or individual inputs.")
        rows = json.loads(request["rows"], parse_float=Decimal, object_pairs_hook=_object)
        if not isinstance(rows, list):
            raise CompileError("Supply a JSON array of input rows.")
        batch = plan.for_batch(len(rows) if cap is None else cap, **limits)
        return json.dumps([_encoded(plan, row) for row in batch(rows)])
    if cap is not None:
        raise CompileError("Use --max-rows with --batch.")
    plan.check_budget(**limits)
    values = {}
    for field in request["values"]:
        name, sep, value = field.partition("=")
        if not sep or not name or name in values:
            raise CompileError("Supply each input once as NAME=VALUE, e.g. price=19.99.")
        values[name] = value
    result = _encoded(plan, plan(**values))
    if isinstance(result, dict):
        return json.dumps(result)
    if isinstance(result, bool):
        return "Yes" if result else "No"
    return result


def _encoded(plan, result):
    if isinstance(result, dict):
        return {r.name: _value(r.output, result[r.name]) for r in plan._results}
    return _value(plan._output, result)


def _value(out, result):
    if isinstance(result, bool):
        return result
    if isinstance(result, Fraction):
        text = fmpz(result.numerator).str()
        return text if result.denominator == 1 else text + "/" + fmpz(result.denominator).str()
    if isinstance(result, int):
        return f"0x{result:0{8 if out.kind == 'f32' else 16}x}"
    return result


def _timed(request, seconds):
    if not math.isfinite(seconds) or seconds <= 0:
        raise CompileError("Choose a finite, positive timeout in seconds.")
    try:
        worker = subprocess.run(
            [sys.executable, "-m", "schanuel.plan_cli"],
            input=json.dumps(request),
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=seconds,
        )
    except subprocess.TimeoutExpired:
        raise CompileError(
            f"Time limit of {seconds:g} seconds exceeded. No result returned."
        ) from None
    if worker.returncode:
        raise CompileError(worker.stderr.strip() or "The worker stopped without a verified result.")
    return worker.stdout.rstrip("\n")


def main(prog, argv):
    command = argv[0]
    parser = _parser(prog, command)
    args = list(argv[1:])
    if (
        command == "compile"
        and args
        and args[0].startswith("-")
        and not args[0].startswith("--")
        and args[0] != "-h"
    ):
        args[0] = " " + args[0]
    request = vars(parser.parse_intermixed_args(args))
    request["command"] = command
    seconds = request.pop("timeout")
    try:
        if command != "compile":
            path = request.pop("path")
            batch_path = request.pop("batch", None)
            if batch_path is not None:
                if path == batch_path == "-":
                    raise CompileError("Only one of plan and batch may read stdin.")
                request["rows"] = (
                    sys.stdin.read()
                    if batch_path == "-"
                    else Path(batch_path).read_text(encoding="utf-8")
                )
            request["source"] = (
                sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
            )
        print(_execute(request) if seconds is None else _timed(request, seconds))
        return 0
    except (ArithmeticError, OSError, TypeError, ValueError, RecursionError) as exc:
        print(f"{prog} {command}: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    # This entry point only receives the parent CLI's data-only request.
    try:
        print(_execute(json.load(sys.stdin)))
    except (ArithmeticError, OSError, TypeError, ValueError, RecursionError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2) from None
