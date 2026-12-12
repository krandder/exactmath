"""Run from an installed checkout with python benchmarks/bench.py."""

from __future__ import annotations

import argparse
import json
import platform
from collections.abc import Callable
from fractions import Fraction
from statistics import median
from time import perf_counter_ns

import flint
import sympy

from schanuel import Decision, Real, atan, calc, cos, exp, log, pi, real_roots, sqrt
from schanuel.decision import sign


def workloads() -> dict[str, tuple[Callable, int]]:
    q = Fraction
    logs = log(2) + log(3) - log(6)
    radicals = sqrt(5 + 2 * sqrt(6)) - sqrt(2) - sqrt(3)
    machin = 16 * atan(q(1, 5)) - 4 * atan(q(1, 239)) - pi
    fifth = cos(pi / 5) - (1 + sqrt(5)) / 4
    near = exp(pi * sqrt(163)) - 262537412640768744
    x = log(2)
    for _ in range(8):
        x = exp(log(x))
    deep = x - log(2)
    hard = exp(log(1 + q(1, 2**53)) + q(1, 2**4096))
    tiny = logs + q(1, 2**10000)
    expr = exp(pi * sqrt(163))
    certificate = logs.decide().to_json()
    ((quintic, _),) = real_roots([-pi, -1, 0, 0, 0, 1])
    assert quintic**5 - quintic == pi
    assert Decision.from_json(logs, certificate).sign == 0
    assert all(
        x.decide().verify(x) and x.sign() == 0 for x in (logs, radicals, machin, fifth, deep)
    )
    assert near.sign() == -1 and tiny.sign() == 1
    assert hard.to_f64_bits() == 0x3FF0000000000001
    assert expr.to_fixed(6) == "262537412640768744.000000"

    def midpoint():
        sign.cache_clear()
        return hard.to_f64_bits()

    # Call decide() directly for proof benchmarks to bypass the sign cache.
    return {
        "price with tax, parse and format": (
            lambda: calc("price * (1 + tax)", price="19.99", tax="0.075", places=2),
            200,
        ),
        "compare pi with 22/7 by intervals": (lambda: pi.try_cmp(q(22, 7)), 200),
        "enclose exp(pi*sqrt(163)), 4096 bits": (lambda: expr.enclose(4096), 50),
        "nearest binary64 of pi": (pi.to_f64_bits, 500),
        "nearest binary32 of 1/10": (Real("0.1").to_f32_bits, 500),
        "pi, 10000 fractional places": (lambda: pi.to_fixed(10000), 3),
        "prove log product": (logs.decide, 3),
        "replay log product from JSON": (lambda: Decision.from_json(logs, certificate), 3),
        "quintic over pi, 50 fractional places": (lambda: quintic.to_fixed(50), 20),
        "prove nested radical": (radicals.decide, 2),
        "prove Machin formula": (machin.decide, 2),
        "prove cos(pi/5)": (fifth.decide, 2),
        "prove eight exp/log inversions": (deep.decide, 1),
        "Ramanujan near-integer sign": (near.decide, 100),
        "separate zero + 2^-10000": (tiny.decide, 1),
        "binary64, exp near midpoint at 4096 bits": (
            midpoint,
            1,
        ),
    }


def run(repeats: int) -> dict:
    results = {}
    for name, (operation, batch) in workloads().items():
        operation()
        samples = []
        for _ in range(repeats):
            start = perf_counter_ns()
            for _ in range(batch):
                operation()
            samples.append((perf_counter_ns() - start) / batch / 1000)
        results[name] = {
            "median_us": round(median(samples), 2),
            "min_us": round(min(samples), 2),
            "batch": batch,
        }
    return {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "python_flint": flint.__version__,
        "flint": flint.__FLINT_VERSION__,
        "sympy": sympy.__version__,
        "repeats": repeats,
        "timings": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    results = run(args.repeats)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print(f"Median over {args.repeats} warm batches, microseconds per operation")
        for name, row in results["timings"].items():
            print(f"{row['median_us']:12,.2f}   {name}")
