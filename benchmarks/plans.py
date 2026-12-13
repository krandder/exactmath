"""Warm per-call comparisons plus separate build and evidence verification timings."""

from __future__ import annotations

import argparse
import json
import platform
from dataclasses import asdict
from functools import partial
from statistics import median
from time import perf_counter_ns

import flint
import sympy

import exactmath as em


def cases():
    money = em.Input(0, 100_000, places=2)
    coordinate = em.Input(-(10**6), 10**6, places=3)
    return [
        (
            "checkout",
            "price * (1 + tax)",
            {"price": money, "tax": em.Input(0, 1, places=4)},
            {"price": "19.99", "tax": "0.075"},
            {"places": 2},
            "21.49",
        ),
        (
            "checked division",
            "bill / people",
            {"bill": money, "people": em.Input(0, 20)},
            {"bill": "10.00", "people": 3},
            {"places": 2, "require": "people > 0"},
            "3.33",
        ),
        (
            "distance",
            "hypot(x,y) <= radius",
            {"x": coordinate, "y": coordinate, "radius": money},
            {"x": "3.000", "y": "4.000", "radius": "5.00"},
            {},
            True,
        ),
        (
            "circle area",
            "pi * radius²",
            {"radius": em.Input(0, 10**10, places=2)},
            {"radius": "7.00"},
            {"places": 2},
            "153.94",
        ),
        (
            "hidden identity at a tie",
            "x + (atan(1/2) + atan(1/3) - pi/4)",
            {"x": em.Input(-(10**6), 10**6, places=3)},
            {"x": "1.005"},
            {"places": 2},
            "1.00",
        ),
        (
            "interval partition",
            "atan(x) + 1 > 2",
            {"x": em.Input(-(10**6), 10**6)},
            {"x": 2},
            {},
            True,
        ),
    ]


def measure(operation, count):
    start = perf_counter_ns()
    for _ in range(count):
        operation()
    return (perf_counter_ns() - start) / (1000 * count)


def run(repeats):
    rows = {}
    for name, expr, specs, values, options, expected in cases():
        build = partial(em.compile, expr, inputs=specs, **options)
        plan = build()
        data = plan.to_json()
        verify = partial(em.Plan.from_json, data)
        compiled = partial(plan, **values)
        calculator = partial(em.calc, expr, places=options.get("places"), **values)

        if compiled() != expected or verify()(**values) != expected or calculator() != expected:
            raise AssertionError(name)
        jobs = [
            ("build", build, 1),
            ("verify", verify, 1),
            ("compiled", compiled, 300),
            ("calculator", calculator, 30),
        ]
        samples = {job: [] for job, _, _ in jobs}
        for trial in range(repeats):
            for job, operation, batch in jobs if trial % 2 == 0 else reversed(jobs):
                samples[job].append(measure(operation, batch))
        rows[name] = {
            "expression": expr,
            "inputs": values,
            "grid_before_requirements": str(plan.grid_size),
            "bounds": asdict(plan.bounds),
            "median_us": {k: round(median(nums), 2) for k, nums in samples.items()},
            "batch": {job: batch for job, _, batch in jobs},
        }
    return {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "flint": flint.__FLINT_VERSION__,
        "python_flint": flint.__version__,
        "sympy": sympy.__version__,
        "repeats": repeats,
        "method": "Warm medians in microseconds. Calculator includes parsing. Compiled includes input checks. Build and verification measured separately.",
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    print(json.dumps(run(args.repeats), indent=2, ensure_ascii=False))
