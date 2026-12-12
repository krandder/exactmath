"""Regression cases selected to stress branch, dependency and precision decisions."""

from fractions import Fraction as Q
from random import Random

import gmpy2 as mp
import pytest

from schanuel import (
    Algebraic,
    Complex,
    Rounding,
    acos,
    asin,
    atan,
    cos,
    e,
    exp,
    i,
    log,
    pi,
    sin,
    sqrt,
    tan,
)


def test_gauss_heptadecagon_and_cyclotomic_root_selection():
    r = sqrt(17)
    s, t = sqrt(34 - 2 * r), sqrt(34 + 2 * r)
    radical = (r - 1 + s + 2 * sqrt(17 + 3 * r - s - 2 * t)) / 16
    trig = cos(2 * pi / 17)
    assert trig.algebraic() == radical.algebraic() == Algebraic.cos_pi(Q(2, 17))
    x = trig - radical
    d = x.decide()
    assert d.method == "algebraic" and d.sign == 0 and d.verify(x)
    assert not d.verify(x + 1)
    assert (x + Q(1, 1 << 400)).sign() == 1
    assert Algebraic.cos_pi(Q(2, 17)) != Algebraic.cos_pi(Q(4, 17))
    assert Algebraic.sin_pi(Q(-1, 6)) == Q(-1, 2)
    assert (sin(pi / 6) + cos(2 * pi / 3)).algebraic() == 0
    assert (sin(pi / 4) ** 2 + cos(pi / 4) ** 2).algebraic() == 1
    assert sin(pi / 3).algebraic() == Algebraic(3).sqrt() / 2
    with pytest.raises(ValueError):
        sin(e).algebraic()


def test_mixed_algebraic_and_real_promotions():
    a = Algebraic(2).sqrt()
    assert a + pi == pi + sqrt(2)
    assert a - pi == sqrt(2) - pi
    assert a * pi == pi * sqrt(2)
    assert a / pi == sqrt(2) / pi
    assert a < pi and a <= pi and a > -pi and a >= -pi
    assert a + i == Complex(sqrt(2), 1)


def test_twenty_successive_tower_inversions():
    x = pi
    for _ in range(20):
        x = exp(log(x))
    y = x - pi
    d = y.decide()
    assert d.verify(y) and d.sign == 0
    assert len(d.proof.relations) >= 20


def test_100000_bit_cancellation_has_a_nonzero_interval():
    z = log(2) + log(3) - log(6)
    x = z + Q(1, 2**100000)
    d = x.decide()
    assert d.sign == 1 and d.enclosure.bits >= 100000
    assert d.enclosure.lo > 0 and d.verify(x)


def test_reducible_algebraic_and_exponential_extensions():
    x = sqrt(2) + sqrt(3)
    assert exp(log(5 + 2 * sqrt(6)) / 2) == x
    assert exp(log((pi - e) ** 2) / 2) == pi - e
    assert exp(log((e - pi) ** 2) / 2) != e - pi
    assert log((2 + e) ** 3 / (1 + pi) ** 2) == 3 * log(2 + e) - 2 * log(1 + pi)
    assert (sqrt(pi) + 1) / (sqrt(pi) - 1) == (pi + 1 + 2 * sqrt(pi)) / (pi - 1)
    assert sin(asin(log(2))) == log(2)
    assert cos(acos(log(2))) == log(2)
    assert atan(tan(pi + log(2))) == log(2)
    assert 8 * cos(pi / 7) * cos(2 * pi / 7) * cos(3 * pi / 7) == 1


def test_complex_branches_do_not_distribute_log():
    negative = Complex(-1)
    assert log(negative * negative) != 2 * log(negative)
    assert 2 * log(negative) == 2 * pi * i
    assert log(exp(-3 * pi * i / 2)) == pi * i / 2
    assert log(exp(-3 * pi * i / 2)) != -3 * pi * i / 2
    assert (exp(i * pi * Q(3, 7)) ** 7).real == -1


@pytest.mark.parametrize(
    ("size", "fraction", "one"), [(32, 23, 0x3F800000), (64, 52, 0x3FF0000000000000)]
)
def test_constructed_table_maker_cases(size, fraction, one):
    # exp(log(midpoint) ± δ) falls on a known side by monotonicity, even
    # when thousands of bits are required to separate it from the tie.
    for parity in (0, 1):
        boundary = 1 + Q(2 * parity + 1, 2 ** (fraction + 1))
        for offset in (-1, 0, 1):
            x = exp(log(boundary) + Q(offset, 2**3000))
            expected = one + parity + (parity if not offset else int(offset > 0))
            assert (x.to_f32_bits() if size == 32 else x.to_f64_bits()) == expected
            assert x.to_fixed(1) == "1.0"


def test_large_argument_reduction_against_mpfr():
    for power in [511, 2048, 12000, 50000]:
        a = 1 << power
        for fun, ref in [(sin, mp.sin), (cos, mp.cos)]:
            with mp.context(precision=53, emax=100000, emin=-100000):
                expected = float(ref(mp.mpfr(a)))
            assert fun(a).to_f64() == expected


def test_seeded_hidden_identical_angles_and_logs():
    rng = Random(95521)
    for _ in range(12):
        a, b = rng.sample(range(2, 12), 2)
        m, n = rng.sample(range(1, 6), 2)
        assert log(Q(a**m, b**n)) == m * log(a) - n * log(b)
        x, y = log(a), sqrt(b)
        assert sin(x + y) == sin(x) * cos(y) + cos(x) * sin(y)
        assert exp(x + y) == a * exp(y)


def test_decimal_ties_on_an_exponential_boundary():
    for m in [1234, 1235, 9999]:
        midpoint = Q(2 * m + 1, 2000)
        for side in (-1, 0, 1):
            x = exp(log(midpoint) + Q(side, 2**600))
            target = m + (m % 2 if not side else int(side > 0))
            assert Q(x.to_fixed(3)) == Q(target, 1000)
            assert Q((-x).to_fixed(3, mode=Rounding.TOWARD_POSITIVE)) == -Q(m, 1000)
