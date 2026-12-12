from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as Q
from itertools import product
from random import Random

import gmpy2 as mp
import pytest
from flint import ctx
from hypothesis import given, settings
from hypothesis import strategies as st

from schanuel import Ball, Dyadic, Indeterminate
from schanuel.ball import workprec


@settings(max_examples=250, derandomize=True)
@given(
    st.lists(
        st.fractions(min_value=-(10**20), max_value=10**20, max_denominator=10**9),
        min_size=4,
        max_size=4,
    ),
    st.integers(2, 256),
)
def test_every_corner_and_interior(qs, bits):
    a, b = sorted(qs[:2])
    c, d = sorted(qs[2:])
    x, y = Ball.interval(a, b, bits), Ball.interval(c, d, bits + 1)
    sums, diffs, prods = x + y, x - y, x * y
    divs = x / y if y.sign else None
    for s, t in product([a, b, (a + b) / 2], [c, d, (c + d) / 2]):
        assert sums.contains(s + t)
        assert diffs.contains(s - t)
        assert prods.contains(s * t)
        if divs is not None:
            assert divs.contains(s / t)


def mpfr_bounds(op, x, bits):
    for direction in (mp.RoundDown, mp.RoundUp):
        with mp.context(precision=bits + 120, round=direction):
            y = op(mp.mpfr(mp.mpq(x.numerator, x.denominator))) if x is not None else op()
            n, d = y.as_integer_ratio()
            yield Q(int(n), int(d))


@pytest.mark.parametrize("bits", [17, 53, 113, 257, 1024, 4096])
@pytest.mark.parametrize("name", ["exp", "log", "sqrt", "sin", "cos", "atan"])
def test_mpfr_differential_dyadic_points(bits, name):
    rng = Random(0xC0FFEE + bits)
    values = [Q(rng.randint(-(2**18), 2**18), 2**12) for _ in range(32)]
    values += [Q(0), Q(1), Q(1, 1 << 101), Q(4097, 4096)]
    if name != "exp":
        values.append(Q((1 << 600) + 1, 1 << 220))
    for x in values:
        if name in ("log", "sqrt") and x <= 0:
            continue
        ball = getattr(Ball.point(x, bits), name)()
        # At high argument reduction cost the dyadic point itself may be
        # rounded here. Use enough MPFR precision to represent x exactly.
        precision = max(bits, x.numerator.bit_length())
        lo, hi = mpfr_bounds(getattr(mp, name), x, precision)
        assert ball.lo <= lo <= hi <= ball.hi
        if abs(x) <= 64:
            assert ball.width <= max(1, abs(hi)) * Q(2048, 1 << bits)


@pytest.mark.parametrize("bits", [8, 24, 53, 512, 4096, 16384])
def test_pi(bits):
    lo, hi = mpfr_bounds(mp.const_pi, None, bits)
    p = Ball.pi(bits)
    assert p.lo <= lo < hi <= p.hi
    assert p.width <= Q(16, 1 << bits)


def test_extrema_and_endpoints():
    assert Ball.interval(1, 2).sin().contains(1)
    assert Ball.interval(-1, 1).cos().contains(1)
    assert Ball.interval(-4, -2).cos().contains(-1)
    assert Ball.interval(0, 100).sqrt().lo == 0
    x = Ball.interval(-1, 7)
    assert (4 - x).lo == -3
    assert (4 + x).hi == 11
    assert (3 * x).lo == -3
    assert (1 / Ball.interval(-3, -1)).contains(-1)
    assert (-x).lo == -7
    assert (x + Ball.pi(512)).bits == 512
    assert x.sign is None
    assert Ball.point(0).sign == 0


def test_domains_and_types():
    with pytest.raises(Indeterminate):
        Ball.interval(-1, 2).sqrt()
    with pytest.raises(Indeterminate):
        Ball.interval(0, 1).log()
    with pytest.raises(Indeterminate):
        2 / Ball.interval(-1, 1)
    with pytest.raises(ValueError):
        Ball.interval(5, 3)
    with pytest.raises(ValueError):
        Ball.point(1, 1)
    with pytest.raises(TypeError):
        Ball.point(0.1)
    with pytest.raises(ValueError):
        Dyadic(0, 0).order()


def test_large_binary_exponent_is_compact():
    x = Ball.point(10**10).exp()
    assert x.lower.order() == x.upper.order() == 14_426_950_408
    assert x.lower.mantissa.bit_length() <= x.bits
    assert x.log().contains(10**10)


def test_nested_precision_and_threads():
    saved = ctx.prec
    with pytest.raises(RuntimeError), workprec(83):
        assert ctx.prec == 83
        assert Ball.pi(44).bits == 44
        assert ctx.prec == 83
        raise RuntimeError
    assert ctx.prec == saved
    sizes = [13, 111, 233, 257, 900, 2222] * 40
    with ThreadPoolExecutor(8) as workers:
        values = list(workers.map(Ball.pi, sizes))
    assert values == [Ball.pi(p) for p in sizes]
    assert ctx.prec == saved
