"""Independent rational oracles for quantized formulas and Euclidean distances."""

import math
import operator
from fractions import Fraction as Q
from itertools import product
from random import Random

import pytest

import exactmath as em
from exactmath import CompileError, Input, InputError, Plan, Rounding
from schanuel._runtime import execute
from schanuel.rounding import BINARY32, BINARY64


@pytest.mark.parametrize("places", [-6, -2, -1, 0, 1, 2, 6])
def test_intermediate_decimal_rounding_across_large_grid(places):
    spec = Input(-(10**8), 10**8, places=4)
    total = em.function(x=spec, y=spec, max_cases=1)(
        lambda x, y: round(x, places) + round(y, places)
    )
    assert total.bounds.strategy == "arithmetic"
    assert Plan.from_json(total.to_json()) == total
    rng = Random(938815)
    ticks = [rng.randint(-(10**12), 10**12) for _ in range(250)]
    if places < 4:
        half = 5 * 10 ** (3 - places)
        ticks += [j * half + k for j in range(-9, 10, 2) for k in (-1, 0, 1)]
    for a, b in zip(ticks, reversed(ticks), strict=True):
        x, y = Q(a, 10000), Q(b, 10000)
        assert total(x, y) == round(x, places) + round(y, places)
        for n, d in execute(total._steps, (a, b)):
            assert d > 0 and max(n.bit_length(), d.bit_length()) <= total.bounds.max_bits


def test_intermediate_rounding_is_explicit_and_independent_of_final_mode():
    spec = Input(0, 1000, places=3)
    line = em.compile(
        "round(a, 2) + round(b, 2)",
        a=spec,
        b=spec,
        places=2,
        mode=Rounding.TOWARD_POSITIVE,
        max_cases=1,
    )
    once = em.compile("a+b", a=spec, b=spec, places=2)
    assert line("1.005", "1.005") == "2.00"
    assert once("1.005", "1.005") == "2.01"
    assert line("1.015", "1.015") == "2.04"


@pytest.mark.parametrize("fn", [math.floor, math.ceil, round])
def test_integer_rounding_and_guard(fn):
    f = em.function(x=Input(-100000, 100000, places=1), max_cases=1)(lambda x: fn(x))
    for x in (Q(n, 10) for n in range(-101, 102)):
        assert f(x) == fn(x)
    g = em.compile("1/round(x)", x=Input(-1000, 1000, places=1), require="round(x) != 0")
    assert g("2.5") == Q(1, 2)
    with pytest.raises(InputError):
        g("-0.5")


@pytest.mark.parametrize("places", ["1e10", "-1e10", "1000", "-1000"])
def test_oversize_rounding_scale_is_rejected_without_expansion(places):
    with pytest.raises(CompileError, match="max_bits"):
        em.compile(f"round(x, {places})", x=Input(-1, 1), max_bits=100)


@pytest.mark.parametrize(
    "op,fn",
    [
        ("=", operator.eq),
        ("!=", operator.ne),
        ("<", operator.lt),
        ("<=", operator.le),
        (">", operator.gt),
        (">=", operator.ge),
    ],
)
@pytest.mark.parametrize("reverse", [True, False])
def test_distance_against_signed_threshold(op, fn, reverse):
    grid = Input(-(10**10), 10**10, places=2)
    lhs, rhs = "hypot(x,y)", "r"
    if reverse:
        lhs, rhs = rhs, lhs
    f = em.compile(f"{lhs} {op} {rhs}", x=grid, y=grid, r=grid, max_cases=1)
    assert f.bounds.strategy == "arithmetic"
    assert f == Plan.from_json(f.to_json())
    for x, y, r in product([0, 3, -4], [0, -3, 4], [-5, -1, 0, 1, Q(499, 100), 5, Q(501, 100), 6]):
        left, right = (x * x + y * y, r * r) if r >= 0 else (1, 0)
        assert f(x, y, r) is (fn(right, left) if reverse else fn(left, right))


def test_two_distances_square_root_guards_and_refusals():
    grid = Input(-(10**8), 10**8)
    test = em.compile("hypot(x, y) <= sqrt(z)", x=grid, y=grid, z=grid, require="z>=0", max_cases=1)
    assert test(3, 4, 25) is True
    assert test(3, 4, 24) is False
    with pytest.raises(InputError):
        test(0, 0, -1)
    with pytest.raises(CompileError, match="negative"):
        em.compile("sqrt(x) < -2", x=grid)
    with pytest.raises(CompileError, match="negative"):
        em.compile("sqrt(x)", x=grid, binary="f64")
    with pytest.raises(CompileError, match="max_bits"):
        em.compile("hypot(x,y)", x=grid, y=grid, binary="f64", max_bits=64)


@pytest.mark.parametrize("fmt", [BINARY32, BINARY64])
@pytest.mark.parametrize("mode", list(Rounding))
def test_compiled_square_root_at_ieee_boundaries(fmt, mode):
    # Form exact squared midpoints between consecutive codes. The desired
    # encoding follows from order and parity, with no floating-point oracle.
    limit = 1 << 2250
    f = em.compile(
        "sqrt(n/d)",
        n=Input(0, limit),
        d=Input(1, limit),
        max_bits=4600,
        binary=f"f{fmt.total}",
        max_cases=1,
        mode=mode,
    )
    assert f.bounds.strategy == "arithmetic"
    assert f == Plan.from_json(f.to_json())
    assert f(0, 1) == 0
    for k in (
        0,
        1,
        2,
        (1 << fmt.fraction) - 1,
        1 << fmt.fraction,
        (fmt.emax << fmt.fraction) - 1,
        fmt.emax << fmt.fraction,
        (fmt.emax << fmt.fraction) + 1,
        fmt.infinity - 2,
        fmt.infinity - 1,
    ):
        lo, hi = fmt.value(k), fmt.value(k + 1)
        for side in (-1, 0, 1):
            q = ((lo + hi) / 2 + side * (hi - lo) / 8) ** 2
            if mode is Rounding.TOWARD_POSITIVE:
                up = True
            elif mode in (Rounding.TOWARD_ZERO, Rounding.TOWARD_NEGATIVE):
                up = False
            else:
                up = side > 0 or (side == 0 and (mode is Rounding.NEAREST_AWAY or k % 2))
            assert f(q.numerator, q.denominator) == k + up
        assert f((lo**2).numerator, (lo**2).denominator) == k
    assert f(limit, 1) == fmt.infinity - (mode in (Rounding.TOWARD_ZERO, Rounding.TOWARD_NEGATIVE))


@pytest.mark.parametrize("fmt", ["f32", "f64"])
@pytest.mark.parametrize("mode", list(Rounding))
def test_compiled_hypot_against_eager_rounding(fmt, mode):
    grid = Input(-(10**6), 10**6, places=2)
    f = em.compile("hypot(x,y)", x=grid, y=grid, binary=fmt, mode=mode, max_cases=1)
    rng = Random(121111)
    for _ in range(50):
        x, y = [Q(rng.randrange(-(10**8), 10**8), 100) for _ in range(2)]
        assert f(x, y) == getattr(em.sqrt(x * x + y * y), f"to_{fmt}_bits")(mode)


def test_normal_inputs_need_no_subnormal_shifts():
    f = em.compile("x", x=Input(-1000, 1000), binary="f64", max_bits=64)
    assert f.bounds.max_bits == 64
    for x in (-1000, -1, 0, 1, 255, 1000):
        assert f(x) == em.Real(x).to_f64_bits()
    g = em.compile("sqrt(x)", x=Input(0, 1000), binary="f64", max_bits=128)
    assert g.bounds.max_bits <= 128
    assert g(3) == em.sqrt(3).to_f64_bits()
    p = em.compile("pi*x", x=Input(-1000, 1000), binary="f64", max_bits=384)
    assert p.bounds.max_bits <= 384
    for x in (-1000, -1, 0, 1, 255, 1000):
        assert p(x) == (em.pi * x).to_f64_bits()


@pytest.mark.parametrize("exponent", [-1080, -1022, -151, -126, -1, 0, 16, 128, 1025])
@pytest.mark.parametrize("fmt", ["f32", "f64"])
@pytest.mark.parametrize("mode", list(Rounding))
def test_reachable_binade_lattice(exponent, fmt, mode):
    # The 1/100 grid tests the downward order bound for a non-power-of-two
    # denominator. Include exact zero and negative inputs at both extremes.
    expr = f"(pi * 2^({exponent}))*x"
    plan = em.compile(
        expr, x=Input(-10, 10, places=2), binary=fmt, mode=mode, max_cases=1, max_bits=8192
    )
    for x in (-10, Q(-1, 100), 0, Q(1, 100), 1, 10):
        assert plan(x) == getattr(em.parse(expr, x=x), f"to_{fmt}_bits")(mode)
