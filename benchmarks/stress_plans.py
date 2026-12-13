"""Seeded formula synthesis plus an independent directed MPFR oracle for π plans."""

from __future__ import annotations

import argparse
import json
import math
import operator
import struct
from fractions import Fraction as Q
from random import Random
from time import perf_counter

import gmpy2 as mp

import exactmath as em


def expression(rng, depth):
    """Build text and a second implementation using only Fraction operations."""
    if not depth:
        return rng.choice(
            [
                ("x", lambda x, y: x),
                ("y", lambda x, y: y),
                ("-7/3", lambda x, y: Q(-7, 3)),
                ("0.005", lambda x, y: Q(1, 200)),
                ("1", lambda x, y: Q(1)),
            ]
        )
    a, f = expression(rng, depth - 1)
    op = rng.choice(("+", "-", "*", "/", "^", "min", "max", "abs", "ceil", "floor", "round"))
    if op == "^":
        return f"({a})^2", lambda x, y: f(x, y) ** 2
    if op == "round":
        places = rng.randrange(-2, 5)
        return f"round({a},{places})", lambda x, y: round(f(x, y), places)
    if op in ("abs", "ceil", "floor"):
        unary = {"abs": abs, "ceil": math.ceil, "floor": math.floor}[op]
        return f"{op}({a})", lambda x, y: Q(unary(f(x, y)))
    b, g = expression(rng, depth - 1)
    if op == "/":
        return f"({a})/(1+abs({b}))", lambda x, y: f(x, y) / (1 + abs(g(x, y)))
    if op in ("min", "max"):
        pick = min if op == "min" else max
        return f"{op}({a},{b})", lambda x, y: pick(f(x, y), g(x, y))
    func = {"+": operator.add, "-": operator.sub, "*": operator.mul}[op]
    return f"({a}){op}({b})", lambda x, y: func(f(x, y), g(x, y))


def arithmetic(rng, count, samples):
    spec = em.Input(-100, 100, places=2)
    for _ in range(count):
        source, reference = expression(rng, rng.randint(2, 5))
        plan = em.compile(source, x=spec, y=spec, max_cases=1)
        checked = em.Plan.from_json(plan.to_json())
        if checked != plan:
            raise AssertionError(source)
        for j in range(samples):
            ticks = (-10000, -1, 0, 1, 10000)
            if j < 25:
                x, y = Q(ticks[j // 5], 100), Q(ticks[j % 5], 100)
            else:
                x, y = [Q(rng.randint(-10000, 10000), 100) for _ in range(2)]
            expected = reference(x, y)
            actual = checked(x, y)
            if actual != expected:
                raise AssertionError((source, x, y, expected, actual))
    return count * samples


def pi_bounds():
    values = []
    for direction in (mp.RoundDown, mp.RoundUp):
        with mp.context(precision=3000, round=direction):
            n, d = mp.const_pi().as_integer_ratio()
            values.append(Q(int(n), int(d)))
    if not values[0] < values[1]:
        raise AssertionError("directed π bounds did not separate")
    return values


def ieee(rng, count):
    """Independently round both exact MPFR endpoints, including signed subnormals."""
    lo, hi = pi_bounds()
    limit = 1 << 1128
    points = []
    for j in range(count):
        scale = rng.choice(
            [
                rng.randrange(-1100, 1100),
                rng.randrange(-1090, -990),
                rng.randrange(-160, -120),
                rng.randrange(110, 140),
                rng.randrange(990, 1030),
            ]
        )
        a, b = rng.randint(-(1 << 18), 1 << 18) << max(0, scale), 1 << max(0, -scale)
        # Include offsets and near cancellations as well as pure coefficients.
        c, d = rng.choice(
            [
                (0, 1),
                (rng.randrange(-100, 101), rng.randint(1, 100)),
                (-round(Q(a, b) * lo * 100), 100),
            ]
        )
        endpoints = sorted(Q(a, b) * p + Q(c, d) for p in (lo, hi))
        points.append(((a, b, c, d), endpoints))
    counters = 0
    for fmt, bits in (("f32", 32), ("f64", 64)):
        pack = struct.Struct(">f" if bits == 32 else ">d").pack
        for mode, direction in (
            (em.Rounding.NEAREST_EVEN, mp.RoundToNearest),
            (em.Rounding.TOWARD_ZERO, mp.RoundToZero),
            (em.Rounding.TOWARD_NEGATIVE, mp.RoundDown),
            (em.Rounding.TOWARD_POSITIVE, mp.RoundUp),
        ):
            plan = em.compile(
                "pi*a/b+c/d",
                a=em.Input(-limit, limit),
                b=em.Input(1, limit),
                c=em.Input(-limit, limit),
                d=em.Input(1, 100),
                max_bits=16384,
                binary=fmt,
                mode=mode,
                max_cases=1,
            )
            plan = em.Plan.from_json(plan.to_json())
            for args, ends in points:
                with mp.context(mp.ieee(bits), round=direction):
                    codes = [
                        int.from_bytes(
                            pack(float(mp.mpfr(mp.mpq(q.numerator, q.denominator)))), "big"
                        )
                        for q in ends
                    ]
                actual = plan(*args)
                if codes[0] != codes[1] or actual != codes[0]:
                    raise AssertionError((fmt, mode, args, codes, actual))
                counters += 1
    return counters


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=271828)
    parser.add_argument("--formulas", type=int, default=500)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--ieee", type=int, default=2000)
    args = parser.parse_args()
    if min(args.formulas, args.samples, args.ieee) < 0:
        parser.error("counts must be nonnegative")
    rng = Random(args.seed)
    start = perf_counter()
    print(
        json.dumps(
            {
                "seed": args.seed,
                "plans_replayed": args.formulas + 8,
                "rational_checks": arithmetic(rng, args.formulas, args.samples),
                "directed_mpfr_checks": ieee(rng, args.ieee),
                "seconds": round(perf_counter() - start, 3),
            }
        )
    )
