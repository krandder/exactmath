"""MPFR endpoint oracles for composed functions with rational input error."""

import struct
from fractions import Fraction
from random import Random

import gmpy2 as mp
import pytest

from schanuel import Rounding, exp, log, sin, sqrt


def bounds(q, precision):
    # On [0,1] both sqrt and sin(sqrt(t)) are increasing. In the second
    # term the numerator decreases and the positive denominator increases.
    # Compute those pieces in opposite directions before the final division.
    with mp.context(precision=precision, round=mp.RoundDown):
        lo = mp.mpfr(mp.mpq(q.numerator, q.denominator))
        d_lo = 1 + mp.log(1 + lo)
    with mp.context(precision=precision, round=mp.RoundUp):
        hi = mp.mpfr(mp.mpq(q.numerator, q.denominator))
        d_hi = 1 + mp.log(1 + hi)
        upper = mp.sin(mp.sqrt(hi)) + mp.exp(-lo) / d_lo
    with mp.context(precision=precision, round=mp.RoundDown):
        lower = mp.sin(mp.sqrt(lo)) + mp.exp(-hi) / d_hi
    return [Fraction(*map(int, value.as_integer_ratio())) for value in (lower, upper)]


@pytest.mark.parametrize("precision", [80, 256, 1024, 4096])
def test_composed_mpfr_enclosures_and_rounding(precision):
    rng = Random(8247 + precision)
    for _ in range(24):
        q = Fraction(rng.randrange(1, 10**24), 10**24)
        x = sin(sqrt(q)) + exp(-q) / (1 + log(1 + q))
        b = x.enclose(precision)
        lower, upper = bounds(q, precision + 180)
        assert b.lo <= lower <= upper <= b.hi
        for size in (32, 64):
            pack = struct.Struct(">f" if size == 32 else ">d").pack
            for mode, direction in [
                (Rounding.NEAREST_EVEN, mp.RoundToNearest),
                (Rounding.TOWARD_POSITIVE, mp.RoundUp),
                (Rounding.TOWARD_NEGATIVE, mp.RoundDown),
                (Rounding.TOWARD_ZERO, mp.RoundToZero),
            ]:
                with mp.context(mp.ieee(size), round=direction):
                    codes = [
                        int.from_bytes(
                            pack(float(mp.mpfr(mp.mpq(t.numerator, t.denominator)))), "big"
                        )
                        for t in (lower, upper)
                    ]
                actual = x.to_f32_bits(mode) if size == 32 else x.to_f64_bits(mode)
                assert codes[0] == codes[1] == actual
