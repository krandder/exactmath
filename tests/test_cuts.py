from fractions import Fraction
from itertools import product
from random import Random

import pytest

import exactmath as em
from exactmath import CompileError, Input, InputError, Plan, Real, Rounding, pi
from schanuel._cuts import representative


@pytest.mark.parametrize("d", [1, 2, 3, 4, 7, 10, 31, 100])
def test_cut_against_every_small_denominator(d):
    target = Real(Fraction(1, d))
    delta = em.exp(-1000)
    for x in (pi, -pi, em.sqrt(2), target - delta, target + delta, -target - delta, delta, -delta):
        cut = representative(x, d, 1024)
        for denom in range(1, d + 1):
            k = (cut * denom).__floor__()
            for i in range(k - 1, k + 3):
                q = Fraction(i, denom)
                assert x.cmp(q) == (cut > q) - (cut < q)


@pytest.mark.parametrize(
    "expr",
    [
        "pi*x²",
        "2pi*x",
        "x*π + 1/3",
        "(x-π)*x",
        "π/x",
        "x/π",
        "x - (x*π + 1/3)",
        "x*(pi/3) - 2*x",
        "x + log(2)",
        "x^2 + sqrt(2)",
        "x + exp(-1000)",
        "-(x * π)",
    ],
)
@pytest.mark.parametrize("mode", list(Rounding))
def test_large_domain_single_constant_rounding(expr, mode):
    f = em.compile(
        expr, x=Input(-(10**8), 10**8, places=2), require="x != 0", places=4, mode=mode, max_cases=1
    )
    assert f.bounds.strategy == "arithmetic"
    assert Plan.from_json(f.to_json()) == f
    for tick in (-(10**10), -10001, -373, -100, -1, 1, 10, 73, 109, 1911, 10**10):
        x = Fraction(tick, 100)
        assert f(x) == em.parse(expr, x=x).to_fixed(4, mode=mode)


@pytest.mark.parametrize("fmt", ["f32", "f64"])
@pytest.mark.parametrize("mode", list(Rounding))
def test_large_domain_ieee(fmt, mode):
    f = em.compile(
        "pi * radius²", radius=Input(0, 10**10, places=2), binary=fmt, mode=mode, max_cases=1
    )
    assert f.bounds.cases == 0
    rng = Random(70993)
    for tick in [0, 1, 10**12] + [rng.randrange(10**12) for _ in range(32)]:
        x = Fraction(tick, 100)
        assert f(x) == getattr(pi * x**2, f"to_{fmt}_bits")(mode)


@pytest.mark.parametrize("n", [-1, 0, 1])
@pytest.mark.parametrize("mode", list(Rounding))
def test_hidden_half_cent_tie_and_nondyadic_neighbours(n, mode):
    expr = f"x*(1.005 + (log(2)+log(3)-log(6)) + ({n})*2^-1000)"
    f = em.compile(expr, x=Input(-(10**8), 10**8), places=2, max_cases=1, mode=mode)
    for x in (-999, -1, 0, 1, 2, 33, 10**8):
        q = x * (Fraction(201, 200) + Fraction(n, 2**1000))
        assert f(x) == Real(q).to_fixed(2, mode=mode)


@pytest.mark.parametrize(
    "expr",
    [
        "x > pi",
        "pi >= x",
        "pi*x >= 10",
        "x/pi < 1/2",
        "exp(x) > 10",
        "10 >= exp(x)",
        "exp(x) > -1",
        "-1 > exp(x)",
        "log(x) <= 1",
        "1 > log(x)",
        "log(x) = log(2)",
        "exp(x) = exp(2)",
    ],
)
def test_comparisons_compile_to_rational_cuts(expr):
    f = em.compile(expr, x=Input("0.01", 100000, places=2), max_cases=1)
    assert f.bounds.strategy == "arithmetic"
    for i in [1, 50, 100, 157, 175, 199, 200, 201, 230, 231, 271, 272, 314, 315, 10000]:
        x = Fraction(i, 100)
        assert f(x) is em.calc(expr, x=x)


@pytest.mark.parametrize(
    "expr",
    [
        "log(exp(x)) = x",
        "exp(log(x)) = x",
        "sqrt(x²) = abs(x)",
        "sqrt(x)^2 = x",
        "sin(x)^2 + cos(x)^2 = 1",
        "cos(x°)² + sin(x°)² = 1",
        "sin(x*x)^2+cos(x*x)^2=1",
    ],
)
def test_variable_identities_on_a_huge_grid_without_a_table(expr):
    f = em.compile(expr, x=Input(1, 10**40), max_cases=1)
    assert f.bounds.strategy == "arithmetic"
    for x in (1, 2, 3, 100, 10**40):
        assert f(x) is True


@pytest.mark.parametrize(
    "expr",
    [
        "exp(log(x))",
        "sqrt(x)^2",
        "sin(1/x)^2+cos(1/x)^2",
        "sin(1/0)^2+cos(1/0)^2",
        "log(x) > 2",
        "sqrt(x)<sqrt(3)",
    ],
)
def test_rewrites_do_not_discard_domain_checks(expr):
    with pytest.raises(CompileError):
        em.compile(expr, x=Input(-1, 1))


def test_guarded_identity():
    f = em.compile("exp(log(x))", x=Input(-100, 100), require="x > 0")
    assert f(42) == 42
    with pytest.raises(InputError):
        f(-42)
    g = em.compile("sin(1/x)^2 + cos(1/x)^2", x=Input(-100, 100), require="x != 0")
    assert g(-5) == 1
    with pytest.raises(InputError):
        g(0)


@pytest.mark.parametrize(
    "expr", ["x + pi = y", "x / pi <= y", "sqrt(x) < sqrt(y)", "log(x) > log(y)", "exp(x) = exp(y)"]
)
def test_two_variable_comparisons(expr):
    f = em.compile(expr, x=Input(1, 10**8), y=Input(1, 10**8), max_cases=1)
    for x, y in product(range(1, 6), repeat=2):
        assert f(x, y) is em.calc(expr, x=x, y=y)


def test_rational_surrogate_never_leaks_to_exact_numeric_api():
    with pytest.raises(CompileError, match="places"):
        em.compile("pi*x", x=Input(1, 10))


@pytest.mark.parametrize(
    "expr",
    [
        "pi*x + pi*y",
        "pi*x - y*pi",
        "(x*pi+1)-(y*pi+3)",
        "3 - (x*pi-y*pi)",
        "2*(pi*x - 1/3) + (pi*y)/4",
        "-(pi*x) + y*pi",
        "pi*x - pi*x",
        "pi*(x+y)",
    ],
)
def test_repeated_coefficients(expr):
    grid = Input(-(10**8), 10**8, places=2)
    f = em.compile(expr, x=grid, y=grid, places=4, max_cases=1)
    assert f.bounds.strategy == "arithmetic"
    assert f == Plan.from_json(f.to_json())
    for x, y in product([-1, 0, 3, Fraction(99, 100)], repeat=2):
        assert f(x, y) == em.parse(expr, x=x, y=y).to_fixed(4)


def test_no_surrogate_for_unrelated_coefficients_or_nonlinear_terms():
    for expr in ["pi*x + sqrt(2)*y", "pi*x * (pi*y)", "x/(pi*y)"]:
        with pytest.raises(CompileError, match="max_cases"):
            em.compile(expr, x=Input(1, 10**6), y=Input(1, 10**6), places=2, max_cases=1)
    with pytest.raises(CompileError, match="zero"):
        em.compile("pi*x/x - pi", x=Input(0, 1), places=2)


@pytest.mark.parametrize(
    "expr",
    [
        "exp(x)>sqrt(2)",
        "exp(x)<exp(pi)",
        "atan(x) > 1",
        "atan(x) < pi/2",
        "atan(x) >= pi/2",
        "-pi/2 < atan(x)",
        "atan(x) != -pi/2",
        "atan(x) = pi/4",
        "atan(x) > atan(2)",
        "atan(x) <= -2",
        "sqrt(x) < pi",
        "hypot(x,1) > pi",
        "-pi > sqrt(x)",
        "pi <= sqrt(x)",
    ],
)
def test_monotone_constants_and_open_limits(expr):
    plan = em.compile(expr, x=Input(0, 10**8, places=2), max_cases=1)
    assert plan.bounds.strategy == "arithmetic"
    assert plan == Plan.from_json(plan.to_json())
    for x in [0, Fraction(1, 2), 1, 2, 3, 4, 9, 10]:
        assert plan(x) is em.calc(expr, x=x)


def test_small_plan_for_pi_times_square():
    area = em.compile("pi*r^2", r=Input(0, 10**10, places=2), places=2, max_steps=5)
    assert area.bounds.max_steps == 5
    assert area(7) == "153.94"
