"""Exhaust small guarded grids using independent rational evaluation."""

from __future__ import annotations

import argparse
import json
import operator
from fractions import Fraction as Q
from itertools import product
from random import Random

import exactmath as em

POINTS = list(product([Q(i, 10) for i in range(-3, 4)], repeat=2))
EXPRESSIONS = {
    "x": lambda x, y: x,
    "y": lambda x, y: y,
    "x-y": lambda x, y: x - y,
    "y-x": lambda x, y: y - x,
    "x+y": lambda x, y: x + y,
    "2*x": lambda x, y: 2 * x,
    "x*2": lambda x, y: 2 * x,
    "abs(x)": lambda x, y: abs(x),
    "x^2": lambda x, y: x * x,
    "x*y": lambda x, y: x * y,
    "round(x*4)": lambda x, y: Q(round(x * 4)),
    "min(x,y)": min,
    "max(x,y)": max,
    "x/(1+y^2)": lambda x, y: x / (1 + y * y),
    "1/(1+x^2)": lambda x, y: 1 / (1 + x * x),
    "-x": lambda x, y: -x,
    "-y": lambda x, y: -y,
    "x+0.1": lambda x, y: x + Q(1, 10),
    "x-0.1": lambda x, y: x - Q(1, 10),
    "x*10": lambda x, y: x * 10,
    "x+0": lambda x, y: x,
    "(x+y)/2": lambda x, y: (x + y) / 2,
    "x*0": lambda x, y: Q(0),
}
COMPARE = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
    "!=": operator.ne,
}


def check(seed, trials):
    rng = Random(seed)
    values = {name: [fn(*pt) for pt in POINTS] for name, fn in EXPRESSIONS.items()}
    for s in ["1", "0", "-0.1", "0.1", "0.2", "0.3"]:
        values[s] = [Q(s)] * len(POINTS)
    spec = em.Input("-0.3", "0.3", places=1)
    passed = excluded = compiled = witnesses = empty = unproved = 0
    for _ in range(trials):
        a, b, c, d = rng.choices(list(values), k=4)
        if rng.random() < 0.7:
            c = rng.choice([a, b])
        if rng.random() < 0.7:
            d = rng.choice([a, b])
        checks = [(a, rng.choice(list(COMPARE)), b)]
        if rng.random() < 0.5:
            checks.append((c, rng.choice(list(COMPARE)), d))
        require = [f"({x}){op}({y})" for x, op, y in checks]
        choose = rng.randrange(4)
        den = [f"({c})", f"({c})-({d})", f"({c})+({d})", f"({c})*({d})"][choose]
        outputs = {"left": a, "right": b, "value": den, "reciprocal": "1/(" + den + ")"}
        report = em.analyze(outputs, x=spec, y=spec, require=require, max_cases=0)
        allowed = {
            j
            for j in range(len(POINTS))
            if all(COMPARE[op](values[x][j], values[y][j]) for x, op, y in checks)
        }

        def divisor(j, c=c, d=d, choose=choose):
            u, w = values[c][j], values[d][j]
            return (u, u - w, u + w, u * w)[choose]

        if not report.ok:
            issue = report.issue
            if issue.code == "domain":
                sample = issue.example
                j = POINTS.index((Q(sample["x"]), Q(sample["y"])))
                if j not in allowed or divisor(j):
                    raise ArithmeticError(("bad example", outputs, require, sample))
                witnesses += 1
            elif issue.code == "empty" and not allowed:
                empty += 1
            elif issue.code == "unproved":
                unproved += 1
            else:
                raise ArithmeticError((outputs, require, issue, allowed))
            continue
        plan = em.Plan.from_json(report.plan.to_json())
        compiled += 1
        for j, (x, y) in enumerate(POINTS):
            try:
                actual = plan(x, y)
            except em.InputError:
                if j in allowed:
                    raise
                excluded += 1
                continue
            dd = divisor(j)
            if (
                j not in allowed
                or not dd
                or actual
                != {"left": values[a][j], "right": values[b][j], "value": dd, "reciprocal": 1 / dd}
            ):
                raise ArithmeticError((outputs, require, actual, x, y, dd))
            passed += 1
    return {
        "seed": seed,
        "trials": trials,
        "compiled": compiled,
        "accepted_rows": passed,
        "excluded_rows": excluded,
        "checked_witnesses": witnesses,
        "proved_empty": empty,
        "inconclusive": unproved,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=564989)
    parser.add_argument("--trials", type=int, default=8000)
    args = parser.parse_args()
    print(json.dumps(check(args.seed, args.trials)))
