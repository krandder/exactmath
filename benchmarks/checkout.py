"""Measure the same four checkout results on a prior wheel and the current build."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns

import exactmath as em

FORMULAS = {
    "subtotal": "price * quantity",
    "tax": "round(price * quantity * tax, 2)",
    "total": "price * quantity + round(price * quantity * tax, 2)",
    "free_shipping": "price * quantity >= 50",
}
GRIDS = {
    "price": em.Input(0, 100_000, places=2),
    "quantity": em.Input(1, 100),
    "tax": em.Input(0, 1, places=4),
}
SEED = 991384


def amounts(value):
    return f"{value // 100}.{value % 100:02d}"


def workload(size):
    rng = Random(SEED)
    points = [
        (0, 1, 0),
        (100, 1, 50),
        (300, 1, 50),
        (1999, 3, 750),
        (5000, 1, 10000),
        (10**7, 100, 10000),
    ]
    while len(points) < size:
        points.append((rng.randint(0, 10**7), rng.randint(1, 100), rng.randint(0, 10000)))
    rows, answers = [], []
    for price, qty, tax in points[:size]:
        rows.append((amounts(price), qty, f"{tax // 10000}.{tax % 10000:04d}"))
        subtotal = price * qty
        charge = round(Fraction(subtotal * tax, 10000))
        answers.append(
            {
                "subtotal": amounts(subtotal),
                "tax": amounts(charge),
                "total": amounts(subtotal + charge),
                "free_shipping": subtotal >= 5000,
            }
        )
    return rows, answers


def separate():
    return tuple(
        em.compile(
            formula,
            inputs={name: grid for name, grid in GRIDS.items() if name in formula},
            places=None if key == "free_shipping" else 2,
            max_cases=0,
        )
        for key, formula in FORMULAS.items()
    )


def grouped():
    return (em.compile(FORMULAS, inputs=GRIDS, places=2, max_cases=0),)


def measure(engine, size, repeats):
    rows, expected = workload(size)
    build = separate if engine == "scalar" else grouped
    plans = build()
    files = [p.to_json() for p in plans]

    def load():
        return tuple(em.Plan.from_json(text) for text in files)

    checked = load()
    if engine == "scalar":
        subtotal, tax, total, eligible = checked

        def run():
            return [
                {
                    "subtotal": subtotal(p, q),
                    "tax": tax(p, q, t),
                    "total": total(p, q, t),
                    "free_shipping": eligible(p, q),
                }
                for p, q, t in rows
            ]
    else:
        batch = checked[0].for_batch(size)

        def run():
            return batch(rows)

    if run() != expected:
        raise ArithmeticError("The compiled checkout differs from the Fraction reference.")

    def timed(fn, count):
        start, cpu = perf_counter_ns(), process_time_ns()
        for _ in range(count):
            result = fn()
        wall_elapsed = perf_counter_ns() - start
        cpu_elapsed = process_time_ns() - cpu
        if fn is run and result != expected:
            raise ArithmeticError("A timed batch produced an incorrect answer.")
        return wall_elapsed / (1000 * count), cpu_elapsed / (1000 * count)

    operations = [("build", build, 8), ("verify", load, 8), ("all_rows", run, 1)]
    samples = {label: [] for label, _, _ in operations}
    for i in range(repeats):
        for label, fn, n in operations if i % 2 else reversed(operations):
            samples[label].append(timed(fn, n))
    times = {}
    for label, data in samples.items():
        wall, cpu = zip(*data, strict=True)
        norm = size if label == "all_rows" else 1
        times[label if norm == 1 else "per_row"] = {
            "median_wall_us": round(median(wall) / norm, 3),
            "median_cpu_us": round(median(cpu) / norm, 3),
            "wall_samples_us": [round(n / norm, 3) for n in wall],
        }
    return {
        "version": version("exactmath"),
        "engine": engine,
        "plans": len(plans),
        "steps_per_row": sum(p.bounds.max_steps for p in plans),
        "max_bits": max(p.bounds.max_bits for p in plans),
        "file_bytes": sum(len(s.encode()) for s in files),
        "expected_sha256": hashlib.sha256(
            json.dumps(expected, sort_keys=True).encode()
        ).hexdigest(),
        "timings": times,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=10000)
    parser.add_argument("--repeats", type=int, default=9)
    parser.add_argument(
        "--baseline-python",
        type=Path,
        help="interpreter with the previous ExactMath wheel installed",
    )
    parser.add_argument("--engine", choices=("scalar", "grouped"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.rows < 2 or args.repeats < 1:
        parser.error("Use at least two rows and a positive repeat count.")
    if args.engine:
        print(json.dumps(measure(args.engine, args.rows, args.repeats)))
        return
    results = {}
    jobs = [
        ("current_separate", sys.executable, "scalar"),
        ("current_grouped", sys.executable, "grouped"),
    ]
    if args.baseline_python:
        jobs.insert(0, ("previous_separate", args.baseline_python, "scalar"))
    for label, python, engine in jobs:
        command = [
            str(python),
            str(Path(__file__).resolve()),
            "--rows",
            str(args.rows),
            "--repeats",
            str(args.repeats),
            "--engine",
            engine,
        ]
        results[label] = json.loads(subprocess.check_output(command, text=True))
    if len({v["expected_sha256"] for v in results.values()}) != 1:
        raise ArithmeticError("Workload mismatch.")
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "machine": platform.machine(),
                "rows": args.rows,
                "repeats": args.repeats,
                "seed": SEED,
                "formulas": FORMULAS,
                "method": "Warm runs in separate interpreters. Each scalar plan takes only its own inputs. Every batch is checked against integer cents and Fraction. Timings include input decoding, all four outputs and row allocation. Build and full verification are measured separately.",
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
