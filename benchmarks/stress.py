"""Deterministic long-run differential and certificate stress tests."""

from __future__ import annotations

import argparse
import json
import struct
from fractions import Fraction as Q
from random import Random
from time import perf_counter

import gmpy2 as mp

from schanuel import Real, Rounding, atan, cos, exp, log, pi, root, sin, sqrt

MODES = (
    (Rounding.NEAREST_EVEN, mp.RoundToNearest),
    (Rounding.TOWARD_NEGATIVE, mp.RoundDown),
    (Rounding.TOWARD_POSITIVE, mp.RoundUp),
    (Rounding.TOWARD_ZERO, mp.RoundToZero),
)
FUNCS = (
    (exp, mp.exp),
    (sin, mp.sin),
    (cos, mp.cos),
    (atan, mp.atan),
    (log, mp.log),
    (sqrt, mp.sqrt),
)


def _differential(rng: Random, samples: int) -> int:
    total = 0
    for j in range(samples):
        scale = rng.choice(
            [
                rng.randrange(-1300, 1250),
                rng.randrange(-155, -120),
                rng.randrange(-1090, -1000),
                rng.randrange(110, 140),
                rng.randrange(990, 1040),
            ]
        )
        q = Q(rng.randrange(-(2**128), 2**128), rng.randrange(1, 2**128)) * Q(2) ** scale
        # This second input must be exactly representable by both MPFR
        # IEEE contexts so the function is rounded directly on the same point.
        fun, reference = FUNCS[j % len(FUNCS)]
        t = Q(rng.randrange(1, 2**22), 2 ** rng.randrange(5, 23))
        if fun not in (log, sqrt) and rng.getrandbits(1):
            t = -t
        x, y = Real(q), fun(t)
        for size in (32, 64):
            convert = Real.to_f32_bits if size == 32 else Real.to_f64_bits
            pack = struct.Struct(">f" if size == 32 else ">d").pack
            for mode, direction in MODES:
                with mp.context(mp.ieee(size), round=direction):
                    expected_q = mp.mpfr(mp.mpq(q.numerator, q.denominator))
                    expected_y = reference(mp.mpfr(mp.mpq(t.numerator, t.denominator)))
                for value, expected in [(x, expected_q), (y, expected_y)]:
                    wanted = int.from_bytes(pack(float(expected)), "big")
                    actual = convert(value, mode)
                    if actual != wanted:
                        raise AssertionError((j, size, mode, str(value), hex(actual), hex(wanted)))
                    total += 1
    return total


def _zeros(rng: Random, cases: int) -> int:
    perturbed = 0
    for j in range(cases):
        a, b, c, d = rng.sample(range(2, 90), 4)
        x, y = Q(a, b), Q(c, d)
        match j % 6:
            case 0:
                z = exp(log(x) + log(y)) - x * y
            case 1:
                alpha = atan(x) + atan(y)
                if x * y == 1:
                    z = alpha - pi / 2
                else:
                    z = alpha - atan((x + y) / (1 - x * y)) - (pi if x * y > 1 else 0)
            case 2:
                u, v = log(x), sqrt(b)
                z = cos(u + v) - cos(u) * cos(v) + sin(u) * sin(v)
            case 3:
                z = (sqrt(a) + sqrt(b)) ** 2 - a - b - 2 * sqrt(a * b)
            case 4:
                n = rng.randint(2, 7)
                z = exp(log(pi + a) / n) - root(pi + a, n)
            case _:
                m, n = rng.randint(1, 6), rng.randint(1, 6)
                z = log(Q(a**m, b**n)) - m * log(a) + n * log(b)
        proof = z.decide()
        if proof.sign or not proof.verify(z):
            raise AssertionError((j, str(z), proof))
        if j % 11 == 0:
            direction = rng.choice((-1, 1))
            almost = z + Q(direction, 2 ** rng.randint(256, 1500))
            sign = almost.decide()
            if sign.sign != direction or not sign.verify(almost):
                raise AssertionError((j, str(almost), sign))
            perturbed += 1
    return perturbed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=167354)
    parser.add_argument("--samples", type=int, default=10000)
    parser.add_argument("--identities", type=int, default=240)
    args = parser.parse_args()
    if args.samples < 0 or args.identities < 0:
        parser.error("counts must be nonnegative")
    rng = Random(args.seed)
    start = perf_counter()
    comparisons = _differential(rng, args.samples)
    perturbed = _zeros(rng, args.identities)
    print(
        json.dumps(
            {
                "seed": args.seed,
                "mpfr_comparisons": comparisons,
                "zero_decisions_verified": args.identities,
                "perturbations_verified": perturbed,
                "seconds": round(perf_counter() - start, 3),
            }
        )
    )
