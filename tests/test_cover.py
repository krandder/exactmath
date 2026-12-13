"""Exhaust the discrete grids behind certified lookup regions, including their seams."""

from fractions import Fraction as Q
from itertools import product

import pytest

import exactmath as em
from exactmath import CompileError, Input, InputError, Plan, Rounding


@pytest.mark.parametrize(
    "source,require",
    [
        ("sin(x^2)", ()),
        ("sin(x^3)", ()),
        ("sin((x-1)^0)", ()),
        ("cos(x^(-2))", "x != 0"),
        ("cos(x^(-3))", "x != 0"),
        ("atan(abs(x)) - 1", ()),
        ("ln(1 + abs(x))", ()),
        ("sin(1 / (x-1))", "x != 1"),
        ("sin(1 / x)", ("x > 0", "1/x <= 5")),
        ("sqrt(sin(x))", "x >= 0"),
    ],
)
def test_every_point_of_a_partition_across_zero(source, require):
    f = em.compile(source, x=Input(-2, 2, places=1), require=require, places=4)
    assert f.bounds.strategy == "partition"
    assert f == Plan.from_json(f.to_json())
    checks = [require] if isinstance(require, str) else require
    for t in range(-20, 21):
        x = Q(t, 10)
        if not all(em.calc(c, x=x) for c in checks):
            with pytest.raises(InputError):
                f(x)
        else:
            assert f(x) == em.parse(source, x=x).to_fixed(4)


@pytest.mark.parametrize(
    "expr",
    [
        "sin(x)^2 >= 0",
        "sin(x)^2 < 0",
        "-(sin(x)^2) <= 0",
        "-(sin(x)^2) > 0",
        "atan(abs(sin(x))) >= 0",
        "atan(x)^0 = 1",
    ],
)
def test_one_region_handles_nonstrict_endpoint_equality(expr):
    f = em.compile(expr, x=Input(-1000, 1000), max_cases=1)
    assert f.bounds.cases == 1
    for x in (-1000, -1, 0, 1, 1000):
        assert f(x) is em.calc(expr, x=x)


@pytest.mark.parametrize("source", ["cos((x-1)^-2)", "ln(x²)", "atan(1/(x+1))", "sqrt(sin(x))"])
def test_a_single_invalid_point_prevents_deployment(source):
    with pytest.raises(CompileError):
        em.compile(source, x=Input(-2, 2), places=0)


@pytest.mark.parametrize("mode", list(Rounding))
def test_partition_lookup_resolves_a_thin_signed_zero_crossing(mode):
    f = em.compile("sin(x) * 2^-1100", x=Input(-3, 3), binary="f64", mode=mode)
    assert f.bounds.cases >= 2
    for x in range(-3, 4):
        assert f(x) == (em.sin(x) * Q(1, 1 << 1100)).to_f64_bits(mode)


def test_two_axis_partition_with_an_excluded_diagonal():
    spec = Input(-3, 3)
    f = em.compile("cos(1/(x-y))", x=spec, y=spec, require="x!=y", places=3)
    assert f.bounds.strategy == "partition"
    assert f.grid_size == 49
    assert Plan.from_json(f.to_json()) == f
    for x, y in product(range(-3, 4), repeat=2):
        if x == y:
            with pytest.raises(InputError):
                f(x, y)
        else:
            assert f(x, y) == em.cos(Q(1, x - y)).to_fixed(3)


def test_depth_and_size_are_independent_budgets():
    with pytest.raises(CompileError, match="max_steps"):
        em.compile("sin(x)", x=Input(0, 128), max_steps=3, max_cases=256, places=8)
    with pytest.raises(CompileError, match="max_cases"):
        em.compile("sin(x)", x=Input(0, 128), max_steps=256, max_cases=3, places=8)


def test_partitions_accept_extreme_underflow_without_expanding_digits():
    f = em.compile("exp(x)", x=Input(-1000000, -999998), places=4)
    assert all(f(x) == "0.0000" for x in range(-1000000, -999997))
