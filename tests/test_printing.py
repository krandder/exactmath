import math
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
    localcontext,
)
from fractions import Fraction as Q
from random import Random

import gmpy2 as mp
import pytest

from schanuel import Real, Rounding, atan, exact_rational, exp, log, pi, sqrt

R = Rounding
DECIMAL_MODES = {
    R.NEAREST_EVEN: ROUND_HALF_EVEN,
    R.NEAREST_AWAY: ROUND_HALF_UP,
    R.TOWARD_NEGATIVE: ROUND_FLOOR,
    R.TOWARD_POSITIVE: ROUND_CEILING,
    R.TOWARD_ZERO: ROUND_DOWN,
}


@pytest.mark.parametrize("mode", list(R))
def test_decimal_differential(mode):
    rng = Random(1085)
    with localcontext() as ctx:
        ctx.prec = 120
        for _ in range(500):
            n, k = rng.randint(-(10**50), 10**50), rng.randrange(60)
            q = Q(n, 10**k)
            d = Decimal(n).scaleb(-k)
            places = rng.randrange(35)
            ref = d.quantize(Decimal(1).scaleb(-places), rounding=DECIMAL_MODES[mode])
            result = Real(q).to_fixed(places, mode=mode)
            assert result == format(ref, "f")


@pytest.mark.parametrize("radix", range(2, 37))
def test_every_radix_and_tie_parity(radix):
    rng = Random(radix)
    for places in [0, 1, 4, 15]:
        scale = radix**places
        for _ in range(12):
            n = rng.randint(-5 * scale, 5 * scale)
            x = Real(Q(2 * n + 1, 2 * scale))
            for mode, want in [
                (R.NEAREST_EVEN, n + n % 2),
                (R.NEAREST_AWAY, n + (n >= 0)),
                (R.TOWARD_NEGATIVE, n),
                (R.TOWARD_POSITIVE, n + 1),
                (R.TOWARD_ZERO, n + (n < 0)),
            ]:
                text = x.to_fixed(places, radix, mode)
                assert int(text.replace(".", ""), radix) == want
                assert len(text.partition(".")[2]) == places


def test_symbolic_ties_both_signs_and_carry():
    z = log(2) + log(3) - log(6)
    eps = Q(1, 2**1000)
    for n in [-1005, -1004, -2, -1, 0, 1, 2, 999, 1000]:
        x = z + Q(2 * n + 1, 200)
        for offset, target in [(-eps, n), (0, n + n % 2), (eps, n + 1)]:
            assert Q((x + offset).to_fixed(2)) == Q(target, 100)
    assert (z + Q(1999, 200)).to_fixed(2) == "10.00"
    assert (z + Q(1999, 200)).to_scientific(3) == "1.00e+1"
    assert (z - Q(1999, 200)).to_scientific(3, 10, mode=R.TOWARD_POSITIVE) == "-9.99e+0"
    assert (z + 1).to_scientific(7, 10) == "1.000000e+0"
    assert (z + Q(1, 1000)).to_scientific(4) == "1.000e-3"
    assert z.to_scientific(3) == "0.00e+0"


def test_floor_ceil_truncation():
    z = 4 * atan(1) - pi
    for n in range(-3, 4):
        assert math.floor(z + n) == math.ceil(z + n) == int(z + n) == n
    assert math.floor(-pi) == -4
    assert math.ceil(-pi) == int(-pi) == -3
    assert (-exp(-(10**10))).to_fixed(5) == "-0.00000"
    assert exp(-(10**10)).to_fixed(3, mode=R.TOWARD_POSITIVE) == "0.001"


def test_exact_and_symbolic_display():
    assert exact_rational(Q(1, 3)) == "0.(3)"
    assert exact_rational(Q(-7, 12)) == "-0.58(3)"
    assert exact_rational(Q(3, 8), 2) == "0.011"
    assert exact_rational(Q(1, 3), 2) == "0.(01)"
    assert exact_rational(Q(1, 5), 16) == "0.(3)"
    assert exact_rational(Q(35), 36) == "z"
    assert str(Real("12.5")) == "25/2"
    assert "log" in str(log(2))
    assert pi.to_fixed(16, 16) == "3.243f6a8885a308d3"
    assert pi.to_scientific(17, 16) == "3.243f6a8885a308d3@+0"
    assert pi.to_scientific(1, 2) == "1@+2"
    assert sqrt(2).to_fixed(20) == "1.41421356237309504880"
    assert exp(pi * sqrt(163)).to_fixed(30) == "262537412640768743.999999999999250072597198185689"
    assert exp(10**10).to_scientific(10) == "1.077750608e+4342944819"
    assert exp(-(10**10)).to_scientific(10) == "9.278584420e-4342944820"


def test_long_pi_against_independent_mpfr_digits():
    places = 12000
    text = pi.to_fixed(places)
    assert len(text) == places + 2
    # MPFR at 4 bits/digit has ample margin. Confirm that both directed
    # endpoints have the same nearest decimal integer.
    rounded = []
    for mode in (mp.RoundDown, mp.RoundUp):
        with mp.context(precision=4 * places, round=mode):
            scaled = mp.const_pi() * mp.mpz(10) ** places
            rounded.append(mp.mpz(mp.floor(scaled + mp.mpfr("0.5"))))
    assert rounded[0] == rounded[1] == mp.mpz(text.replace(".", ""))


@pytest.mark.parametrize("radix", [0, 1, 37, 100, 2.5])
def test_invalid_radix(radix):
    with pytest.raises(ValueError):
        pi.to_fixed(3, radix)
    with pytest.raises(ValueError):
        pi.to_scientific(1, radix)


def test_invalid_places_and_mode():
    with pytest.raises(ValueError):
        pi.to_fixed(-1)
    with pytest.raises(ValueError):
        pi.to_scientific(0)
    with pytest.raises(ValueError):
        Real(0).to_scientific(2, mode="wrong")
