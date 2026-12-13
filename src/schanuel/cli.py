"""Command-line calculator for certified real expressions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from flint import fmpz

from .ball import Ball
from .calculator import automatic, explain_error
from .parser import Comparison, as_real, parse, query
from .printing import shortest
from .rounding import BINARY32, BINARY64, Rounding


def _arguments(prog) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Calculate with exact decimals. Run without an expression for a calculator prompt.",
        epilog=(
            "Try '15% of 80', 'sqrt(2)' or '0.1 + 0.2 = 0.3'. Use ° for degrees. "
            "For reusable formulas, see compile --help, check --help and run --help."
        ),
        allow_abbrev=False,
    )
    parser.add_argument("expression", nargs="?")
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--compare", metavar="OTHER", help="compare exactly with another expression"
    )
    action.add_argument("--sign", action="store_true", help="print -1, 0 or 1")
    action.add_argument(
        "--fixed", "--places", metavar="N", type=int, help="show exactly N places after the point"
    )
    action.add_argument(
        "--digits", metavar="N", type=int, help="significant digits in scientific notation"
    )
    action.add_argument(
        "--f32", action="store_true", help="binary32 bits and shortest round-trip decimal"
    )
    action.add_argument(
        "--f64", action="store_true", help="binary64 bits and shortest round-trip decimal"
    )
    action.add_argument("--ball", metavar="BITS", type=int, help="certified dyadic interval")
    action.add_argument("--symbolic", action="store_true", help="display the expression DAG")
    action.add_argument("--demo", action="store_true", help="run checked examples")
    action.add_argument(
        "--web", action="store_true", help="start the graphical calculator on this computer"
    )
    parser.add_argument("--port", type=int, help="local port for --web (default picks a free port)")
    parser.add_argument(
        "--radix", type=int, default=10, help="base for --fixed or --digits (2 to 36)"
    )
    parser.add_argument("--mode", choices=[mode.value for mode in Rounding], default="nearest-even")
    evidence = parser.add_mutually_exclusive_group()
    evidence.add_argument(
        "--proof", action="store_true", help="replay and summarize a sign or comparison proof"
    )
    evidence.add_argument(
        "--certificate",
        action="store_true",
        help="write the complete sign or comparison evidence as JSON",
    )
    evidence.add_argument(
        "--verify",
        metavar="FILE",
        help="replay evidence for this sign or comparison from FILE or - for stdin",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable result")
    return parser


def _interval(b: Ball) -> str:
    lo, hi = [f"{fmpz(t.mantissa).str()}*2^{fmpz(t.exponent).str()}" for t in (b.lower, b.upper)]
    return f"[{lo}, {hi}]"


def _demo() -> list[dict]:
    examples = [
        ("log(2)+log(3)", "log(6)", "="),
        ("sqrt(5+2*sqrt(6))", "sqrt(2)+sqrt(3)", "="),
        ("16*atan(1/5)-4*atan(1/239)", "pi", "="),
        ("cos(pi/5)", "(1+sqrt(5))/4", "="),
        ("exp(pi*sqrt(163))", "262537412640768744", "<"),
        ("exp(i*pi)", "-1", "="),
        ("log(2)+log(3)-log(6)+2^-2000", "0", ">"),
    ]
    output = []
    for lhs, rhs, expected in examples:
        x = as_real(parse(lhs)) - as_real(parse(rhs))
        decision = x.decide()
        order = ("<", "=", ">")[decision.sign + 1]
        if order != expected or not decision.verify(x):
            raise ArithmeticError("demonstration proof failed")
        output.append(
            {
                "expression": lhs,
                "result": order,
                "other": rhs,
                "method": decision.method,
                "bits": decision.enclosure.bits,
            }
        )
    return output


def _run(args, item) -> dict:
    inline = isinstance(item, Comparison)
    if inline and (
        args.sign
        or args.compare is not None
        or args.f32
        or args.f64
        or args.ball is not None
        or args.symbolic
    ):
        raise ValueError("Use a single number with this option, or enter a comparison on its own.")
    if (args.proof or args.certificate or args.verify is not None) and not (
        inline or args.compare is not None or args.sign
    ):
        raise ValueError("Use proof options with a comparison or --sign.")
    x = item.left - item.right if inline else item
    mode = Rounding(args.mode)
    record = {"expression": args.expression}
    if inline or args.compare is not None or args.sign:
        if args.compare is not None:
            x -= as_real(parse(args.compare))
            record["other"] = args.compare
        if args.verify is not None:
            from .decision import Decision

            saved = sys.stdin.read() if args.verify == "-" else Path(args.verify).read_bytes()
            d = Decision.from_json(x, saved)
        else:
            d = x.decide()
        if args.certificate:
            return {"certificate": d.to_json()}
        if inline:
            record["result"] = item.truth(d.sign)
        else:
            record["result"] = (
                ("<", "=", ">")[d.sign + 1] if args.compare is not None else str(d.sign)
            )
        if args.proof or args.verify is not None:
            if args.verify is None and not d.verify(x):
                raise ArithmeticError("decision failed replay")
            record["proof"] = {
                "method": d.method,
                "bits": d.enclosure.bits,
                "verified": True,
                "enclosure": _interval(d.enclosure),
                "relations": [list(r.vector) for r in d.proof.relations] if d.proof else [],
                "multiplier": str(d.proof.conclusion.multiplier) if d.proof else None,
            }
    elif args.f32 or args.f64:
        fmt = BINARY32 if args.f32 else BINARY64
        raw = fmt.bits(x, mode)
        record["encoding"] = f"0x{raw:0{fmt.total // 4}x}"
        record["result"] = shortest(x, fmt, mode)
    elif args.ball is not None:
        b = x.ball(args.ball)
        record.update(result=_interval(b), bits=b.bits)
    elif args.symbolic:
        record["result"] = str(x)
    elif args.digits is not None:
        record["result"] = x.to_scientific(args.digits, args.radix, mode)
    elif args.fixed is None and args.radix == 10:
        record["result"] = automatic(x, mode)
    else:
        record["result"] = x.to_fixed(30 if args.fixed is None else args.fixed, args.radix, mode)
    return record


def _emit(args, item) -> None:
    record = _run(args, item)
    if args.certificate:
        print(record["certificate"])
        return
    if args.json:
        print(json.dumps(record))
        return
    result = record["result"]
    if isinstance(result, bool):
        result = "Yes" if result else "No"
    print(*([record["encoding"]] if "encoding" in record else []), result)
    if proof := record.get("proof"):
        print(f"Verified {proof['method']} proof at {proof['bits']} bits")
        print(proof["enclosure"])
        if proof["multiplier"]:
            print("Local multiplier", proof["multiplier"])
        for v in proof["relations"]:
            print("Exponent relation", v)


_HELP = """Try 15% of 80, √(3² + 4²), sin(30°), or 0.1 + 0.2 = 0.3.
Use ans for the last exact number, even after changing the display.
Type places 2 for two decimal places, auto to reset, or quit to exit."""
_ERRORS = (ValueError, ArithmeticError, TypeError, RecursionError, OSError)


def _error(args, exc: Exception) -> int:
    message = explain_error(exc)
    if args.json:
        print(json.dumps({"expression": args.expression, "error": message}))
    else:
        print(f"{args.prog}: {message}", file=sys.stderr)
    return 2


def _session(args) -> int:
    interactive = sys.stdin.isatty() and not args.json
    if interactive:
        print("Exact calculator. Type help for examples or quit to exit.")
    ans, status = None, 0
    while True:
        try:
            line = input("› " if interactive else "").strip()
            if not line:
                continue
            args.expression = line
            if line.lower() in ("quit", "exit"):
                break
            if line == "help" and not args.json:
                print(_HELP)
                continue
            if line == "auto" or line.startswith("places "):
                if line == "auto":
                    args.fixed = None
                elif line[7:].isdigit():
                    args.fixed = int(line[7:])
                else:
                    raise ValueError("Use a whole number of places, as in places 2.")
                args.digits = None
                if interactive:
                    print(
                        "Automatic display"
                        if args.fixed is None
                        else f"Decimal places set to {args.fixed}"
                    )
                continue
            item = query(line, ans=ans)
            _emit(args, item)
            if not isinstance(item, Comparison):
                ans = item
        except _ERRORS as exc:
            status = _error(args, exc)
        except EOFError:
            if interactive:
                print()
            break
        except KeyboardInterrupt:
            if not interactive:
                return 130
            print("\nCancelled. The last answer is unchanged.")
    return 0 if interactive else status


def exactmath_main(argv: list[str] | None = None) -> int:
    return main(argv, prog="exactmath")


def main(argv: list[str] | None = None, *, prog: str = "schanuel") -> int:
    parser = _arguments(prog)
    parser.set_defaults(prog=prog)
    # A quoted negative expression such as '-pi/2' is arithmetic. Prefix
    # whitespace so argparse does not mistake it for a group of short flags.
    raw = sys.argv[1:] if argv is None else argv
    if raw and raw[0] in ("compile", "check", "run"):
        from .plan_cli import main as plan_main

        return plan_main(prog, raw)
    args = parser.parse_args(
        [
            " " + s
            if s.startswith("-")
            and not s.startswith("--")
            and s != "-h"
            and len(s) > 1
            and not s[1:].isdigit()
            else s
            for s in raw
        ]
    )
    if args.expression is not None:
        args.expression = args.expression.strip()
    if args.compare is not None:
        args.compare = args.compare.strip()
    if args.demo and args.expression is not None:
        parser.error("supply one expression or --demo")
    if (args.verify is not None or args.certificate) and args.expression is None:
        parser.error("supply the expression whose certificate you want to save or verify")
    if args.demo and args.proof:
        parser.error("--demo already verifies its examples")
    if args.port is not None and not args.web:
        parser.error("--port requires --web")
    if args.web and (args.expression is not None or args.proof or args.json):
        parser.error("run --web on its own, optionally with --port")
    try:
        if args.web:
            from .web import serve

            try:
                return serve(args.port or 0)
            except OSError as exc:
                return _error(args, exc)
        if args.demo:
            rows = _demo()
            if args.json:
                print(json.dumps(rows))
            else:
                for row in rows:
                    print("{expression} {result} {other}    [{method}, {bits} bits]".format(**row))
            return 0
        if args.expression is None:
            return _session(args)
        _emit(args, query(args.expression))
        return 0
    except _ERRORS as exc:
        return _error(args, exc)
    except KeyboardInterrupt:
        return 130
