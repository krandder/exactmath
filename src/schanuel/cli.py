"""Command-line calculator for certified real expressions."""

from __future__ import annotations

import argparse
import json
import sys

from flint import fmpz

from .ball import Ball
from .parser import as_real, parse
from .printing import shortest
from .rounding import BINARY32, BINARY64, Rounding


def _arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="schanuel",
        description="Compare, enclose or round a closed elementary real expression.",
        epilog="Use explicit multiplication. Examples: 'sin(pi/7)', 'log(2)+log(3)', '2^-1075'.",
    )
    parser.add_argument("expression", nargs="?")
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--compare", metavar="OTHER", help="compare exactly with another expression"
    )
    action.add_argument("--sign", action="store_true", help="print -1, 0 or 1")
    action.add_argument(
        "--fixed", metavar="PLACES", type=int, help="fractional places (default 30)"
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
    parser.add_argument(
        "--radix", type=int, default=10, help="base for --fixed or --digits (2 to 36)"
    )
    parser.add_argument("--mode", choices=[mode.value for mode in Rounding], default="nearest-even")
    parser.add_argument(
        "--proof", action="store_true", help="replay and summarize a sign or comparison proof"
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


def _run(args) -> dict:
    x = as_real(parse(args.expression))
    mode = Rounding(args.mode)
    record = {"expression": args.expression}
    if args.compare is not None or args.sign:
        if args.compare is not None:
            x -= as_real(parse(args.compare))
            record["other"] = args.compare
        d = x.decide()
        record["result"] = ("<", "=", ">")[d.sign + 1] if args.compare is not None else str(d.sign)
        if args.proof:
            if not d.verify(x):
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
    else:
        record["result"] = x.to_fixed(30 if args.fixed is None else args.fixed, args.radix, mode)
    return record


def main(argv: list[str] | None = None) -> int:
    parser = _arguments()
    args = parser.parse_args(argv)
    if args.proof and not (args.sign or args.compare is not None):
        parser.error("--proof requires --compare or --sign")
    if args.demo == (args.expression is not None):
        parser.error("supply one expression or --demo")
    try:
        if args.demo:
            rows = _demo()
            if args.json:
                print(json.dumps(rows))
            else:
                for row in rows:
                    print("{expression} {result} {other}    [{method}, {bits} bits]".format(**row))
            return 0
        record = _run(args)
        if args.json:
            print(json.dumps(record))
        else:
            print(*([record["encoding"]] if "encoding" in record else []), record["result"])
            if proof := record.get("proof"):
                print(f"Verified {proof['method']} proof at {proof['bits']} bits")
                print(proof["enclosure"])
                if proof["multiplier"]:
                    print("Local multiplier", proof["multiplier"])
                for v in proof["relations"]:
                    print("Exponent relation", v)
        return 0
    except (ValueError, ArithmeticError, TypeError, RecursionError) as exc:
        print(f"schanuel: {exc}", file=sys.stderr)
        return 2
