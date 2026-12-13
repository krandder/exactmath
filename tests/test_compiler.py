import doctest
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import product
from random import Random

import pytest

import exactmath as em
from exactmath import CompileError, Input, InputError, Plan, Real, Rounding
from schanuel import compiler
from schanuel._runtime import execute
from schanuel.compiler import _digest


def test_guide():
    failed, n = doctest.testmod(compiler)
    assert failed == 0 and n >= 4


def test_checkout_and_budget():
    price = Input(0, 100000, places=2)
    tax = Input(0, 1, places=4)
    total = em.compile("price * (1 + tax)", price=price, tax=tax, places=2)
    assert total("19.99", "0.075") == "21.49"
    assert total(price="19.99", tax=Decimal(".075")) == "21.49"
    assert total(price=100000, tax=1) == "200000.00"
    assert total(0, tax=0) == "0.00"
    assert total.bounds == em.Bounds("arithmetic", 6, 45, 0, 0)
    assert "No runtime proof search" in total.explain()
    assert total == Plan.from_json(total.to_json().encode())
    for limit, value in [("max_bits", 44), ("max_steps", 5)]:
        with pytest.raises(CompileError, match=limit):
            em.compile("price * (1 + tax)", price=price, tax=tax, places=2, **{limit: value})


@pytest.mark.parametrize(
    "amount",
    [
        0.1,
        -1,
        True,
        "0.001",
        "€8",
        "1e5",
        " 1",
        Fraction(1, 3),
        "1" * 5000,
        1 << 100_000,
        Decimal("1e99999999"),
        Decimal("1e-9999999"),
        Decimal("NaN"),
        Decimal("Infinity"),
    ],
    ids=lambda x: type(x).__name__,
)
def test_checked_inputs(amount):
    f = em.compile("amount", amount=Input(0, 10, places=2))
    with pytest.raises(InputError, match="amount"):
        f(amount)


def test_context_independent_decimal_conversion():
    f = em.compile("x", x=Input("-10000.25", "10000.25", places=2))
    with localcontext() as ctx:
        ctx.prec = 1
        for x in ("9999.9900", Decimal("9999.99"), Fraction(999999, 100)):
            assert f(x) == Fraction(999999, 100)
    assert f("0.00") == f("-0.0") == f(Decimal("0E-100000000")) == 0
    assert f("-10000.25") == Fraction(-40001, 4)
    with pytest.raises(InputError):
        f("10000.26")
    with pytest.raises(InputError):
        f(y=3)
    with pytest.raises(InputError):
        f(x=1, y=1)


@pytest.mark.parametrize(
    "lo,hi,places",
    [(1, 0, 0), (1.2, 2, 1), ("0.005", 10, 2), (0, 1, -1), (0, 1, True), ("1/2", 10, 1)],
)
def test_bad_grid(lo, hi, places):
    with pytest.raises(ValueError):
        Input(lo, hi, places=places)


def test_guards_run_before_unsafe_operations():
    params = {"bill": Input(0, 1000, places=2), "people": Input(0, 12)}
    with pytest.raises(CompileError, match="people.*may be zero"):
        em.compile("bill/people", **params)
    f = em.compile("bill/people", **params, require="people > 0", places=2)
    assert f(10, 3) == "3.33"
    with pytest.raises(InputError, match="people > 0"):
        f(10, 0)
    with pytest.raises(CompileError, match="may be zero"):
        em.compile("1/people", **params, require="1/people > 0")
    g = em.compile("bill/people", **params, require=["people > 0", "bill/people <= 50"])
    assert g(100, 2) == 50
    with pytest.raises(InputError, match="bill/people"):
        g(101, 2)
    with pytest.raises(InputError, match="people > 0"):
        g(10, 0)


def test_relational_requirements_and_reversed_order():
    terms = {"start": Input(-1000, 1000), "end": Input(-1000, 1000)}
    for req in ("end > start", "start < end", "start != end", "end - start != 0"):
        f = em.compile("1 / (end - start)", **terms, require=req)
        assert f(1, 3) == Fraction(1, 2)
        with pytest.raises(InputError):
            f(1, 1)
    g = em.compile("sqrt(end - start)", **terms, require="end >= start", places=2)
    assert g(3, 3) == "0.00"
    with pytest.raises(InputError):
        g(4, 3)


@pytest.mark.parametrize(
    "expr",
    [
        "x + y",
        "x - y",
        "x * y",
        "max(x,y,0)",
        "min(-x,y)",
        "x^3 + 2y",
        "1/(1+x^2)",
        "abs(x - y)",
        "x=2y",
        "x^2 >= y",
        "x < y",
        "x != y",
        "x ^ 0",
        "x^-1",
        "15% of x",
        "x/y",
    ],
)
def test_arithmetic_grid_and_register_widths(expr):
    require = {"x/y": "y != 0", "x^-1": "x != 0"}.get(expr, ())
    f = em.compile(expr, x=Input(-2, 2, places=1), y=Input(-3, 3), require=require)
    for tick, y in product(range(-20, 21), range(-3, 4)):
        x = Fraction(tick, 10)
        if (expr == "x/y" and not y) or (expr == "x^-1" and not x):
            with pytest.raises(InputError):
                f(x, y)
            continue
        result = f(x, y)
        if type(result) is bool:
            assert result is em.calc(expr, x=x, y=y)
        else:
            assert result == em.parse(expr, x=x, y=y).rational
        for n, d in execute(f._steps, (tick, y)):
            assert d > 0 and max(n.bit_length(), d.bit_length()) <= f.bounds.max_bits


@pytest.mark.parametrize("mode", list(Rounding))
def test_exact_final_rounding(mode):
    f = em.compile("x/2", x=Input(-1, 1, places=2), places=2, mode=mode)
    for t in range(-100, 101):
        assert f(Fraction(t, 100)) == Real(Fraction(t, 200)).to_fixed(2, mode=mode)


@pytest.mark.parametrize("mode", list(Rounding))
def test_sqrt_halfway_and_adjacent(mode):
    f = em.compile("sqrt(x)", x=Input(0, 10, places=6), places=2, mode=mode)
    for t in (0, 1, 24, 25, 26, 224, 225, 226, 1010024, 1010025, 1010026, 10000000):
        q = Fraction(t, 10**6)
        assert f(q) == em.sqrt(q).to_fixed(2, mode=mode)
    distance = em.compile("hypot(x, y)", x=Input(-99, 99), y=Input(-99, 99), places=3, mode=mode)
    for x, y in product(range(-4, 5), repeat=2):
        assert distance(x, y) == em.sqrt(x * x + y * y).to_fixed(3, mode=mode)


@pytest.mark.parametrize("mode", list(Rounding))
@pytest.mark.parametrize("fmt", ["f32", "f64"])
def test_compiled_ieee_encodings(mode, fmt):
    f = em.compile(
        "x/y", x=Input(-(1 << 1100), 1 << 1100), y=Input(1, 1 << 1100), binary=fmt, mode=mode
    )
    values = [0, 1, 3, 1 << 1024, (1 << 24) + 1, (1 << 53) + 1, 1 << 1100]
    for x, y in product(values, [1, 3, 1 << 150, 1 << 1075, 1 << 24, 1 << 53]):
        for n in (-x, x):
            expected = getattr(Real(Fraction(n, y)), f"to_{fmt}_bits")(mode)
            assert f(n, y) == expected


@pytest.mark.parametrize(
    "expr, kwargs, error",
    [
        ("x", {"max_bits": True}, "max_bits"),
        ("x", {"max_steps": 0}, "max_steps"),
        ("x", {"max_cases": -1}, "max_cases"),
        ("x", {"places": -1}, "decimal"),
        ("x", {"binary": "f16"}, "binary"),
        ("x", {"places": 1, "binary": "f64"}, "binary"),
        ("x>0", {"places": 2}, "comparison"),
        ("sqrt(x)", {"places": 1}, "negative"),
        ("x", {"require": "x< -2"}, "No inputs"),
        ("x", {"require": "x< x"}, "No inputs"),
        ("x", {"require": "x+1"}, "comparison"),
        ("x", {"require": "sin(x)>0"}, "rational"),
        ("x", {"inputs": {"x": Input(0, 1)}}, "once"),
        ("x", {"pi": Input(1, 2)}, "reserved"),
        ("x", {"Y": Input(1, 2)}, "lowercase"),
        ("x+", {}, "expression"),
        ("x**9999999", {"max_bits": 32}, "max_bits"),
        ("pi", {}, "places"),
        ("log(x)", {"places": 2}, "x=-1"),
        ("x/x", {}, "zero"),
        ("y", {}, "Unknown"),
        ("log(x + 2)", {"places": 8, "max_cases": 1}, "max_cases"),
    ],
)
def test_refusals(expr, kwargs, error):
    with pytest.raises(CompileError, match=error):
        em.compile(expr, x=Input(-1, 2), **kwargs)


def test_small_decimal_domain_every_input():
    f = em.compile("log(x)", x=Input(0, 2, places=1), require="x > 0", places=3)
    with pytest.raises(InputError):
        f(0)
    for tick in range(1, 21):
        x = Fraction(tick, 10)
        assert f(x) == em.log(x).to_fixed(3)
    assert Plan.from_json(f.to_json()) == f


def test_interval_proof_uses_regions_not_grid_points():
    f = em.compile("atan(x) + 1 > 2", x=Input(-1_000_000, 1_000_000), max_cases=32)
    assert f.bounds.strategy == "partition"
    assert f.bounds.cases < 30 and f.bounds.max_steps < 32
    for x in (-1000000, -10, 0, 1, 2, 3, 4, 1000000):
        assert f(x) is (x >= 2)
    assert f == Plan.from_json(f.to_json())


@pytest.mark.parametrize(
    "expr",
    [
        "sin(x°) = 1/2",
        "cos(x°) <= 0",
        "sin(x°) >= 0",
        "atan(x) > 1",
        "x² + π > 12",
        "exp(-abs(x)) < 0.1",
    ],
)
def test_whole_ranges_against_scalar_decisions(expr):
    f = em.compile(expr, x=Input(-90, 90))
    for x in range(-90, 91):
        assert f(x) is em.calc(expr, x=x)


def test_proof_replay_does_not_run_any_decision_search(monkeypatch):
    from schanuel import real, tower

    def fail(*args, **kwargs):
        pytest.fail("unexpected symbolic search")

    cases = [
        (em.compile("x + (log(2) + log(3) - log(6))", x=Input(-(10**30), 10**30)), (97,), 97),
        (em.compile("sin(angle°) = 1/2", angle=Input(-90, 90)), (30,), True),
        (em.compile("sqrt(2) + pi", places=2), (), "4.56"),
        (em.compile("1/(1+log(2)+log(3)-log(6))", places=3), (), "1.000"),
    ]
    assert cases[0][0].bounds.proofs >= 1
    monkeypatch.setattr(tower, "Search", fail)
    monkeypatch.setattr(real, "decide", fail)
    plans = [(Plan.from_json(p.to_json()), args, expected) for p, args, expected in cases]
    monkeypatch.setattr(real.Real, "sign", fail)
    monkeypatch.setattr(real.Real, "enclose", fail)
    monkeypatch.setattr(real.Real, "to_fixed", fail)
    monkeypatch.setattr(compiler, "_build", fail)
    for p, args, expected in plans:
        assert p(*args) == expected


def test_corrupt_proof_contract_and_bounds_fail_even_with_updated_checksum():
    plan = em.compile("x+(log(2)+log(3)-log(6))", x=Input(0, 10), places=2)
    for edit in ("flip", "delete", "more", "understate", "format"):
        data = json.loads(plan.to_json())
        del data["sha256"]
        if edit == "flip":
            data["proofs"][-1]["sign"] = 1
        elif edit == "delete":
            data["proofs"].clear()
        elif edit == "more":
            data["proofs"].extend(list(data["proofs"]))
        elif edit == "understate":
            data["bounds"]["max_steps"] = 1
        else:
            data["format"] = "new"
        data["sha256"] = _digest(data)
        with pytest.raises(CompileError):
            Plan.from_json(json.dumps(data))
    for bad in ["{}", "[]", "{", '{"a":1,"a":1}', plan.to_json().replace("log(6)", "log(7)")]:
        with pytest.raises(CompileError):
            Plan.from_json(bad)


def test_deterministic_across_builds_and_threads():
    expr = "x * sin(30°)"

    def build(i):
        p = em.compile(expr, x=Input(-100, 100))
        return p.to_json(), p(i)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(build, range(8)))
    assert len({s for s, _ in results}) == 1
    assert [q for _, q in results] == [Fraction(i, 2) for i in range(8)]


def test_random_rational_circuit_vs_independent_oracle():
    rng = Random(318451)
    amount = Input(-1000, 1000, places=3)
    f = em.compile("((a + b) * (a - b)) / (1 + c^2)", a=amount, b=amount, c=amount)
    for _ in range(1000):
        a, b, c = [Fraction(rng.randrange(-1000000, 1000001), 1000) for _ in range(3)]
        assert f(a, b, c) == (a * a - b * b) / (1 + c * c)


@pytest.mark.parametrize("exponent", ["sin(90°)", "log(exp(2))"])
def test_constant_folding_must_not_relax_the_eager_power_domain(exponent):
    with pytest.raises(em.DomainError):
        em.calc(f"x^{exponent}", x=-1)
    with pytest.raises(CompileError, match="positive base"):
        em.compile(f"x^{exponent}", x=Input(-1, 1), places=2)


@pytest.mark.parametrize("exponent", ["complex(2, 0)", "i/i", "conj(complex(0,0))"])
@pytest.mark.parametrize("expression", ["x^({})", "sin(x^({}))", "x^({}) >= 0"])
def test_complex_exponents_keep_logarithmic_domain(exponent, expression):
    expr = expression.format(exponent)
    with pytest.raises(em.DomainError):
        em.calc(expr, x=0)
    with pytest.raises(CompileError, match="complex log of zero"):
        em.compile(expr, x=Input(0, 1), **({} if ">=" in expr else {"places": 3}))


def test_explicit_projection_changes_power_domain():
    f = em.compile("x^re(complex(2,0))", x=Input(-1, 1))
    assert [f(x) for x in [-1, 0, 1]] == [1, 0, 1]


@pytest.mark.parametrize(
    "expression,options,width",
    [
        ("pi", {"places": 10}, 35),
        ("exp(-100)", {"places": 10}, 34),
        ("-pi", {"binary": "f32"}, 32),
        ("pi", {"binary": "f64"}, 64),
        ("2^x", {"x": Input(10, 11)}, 12),
        ("2^(-x)", {"x": Input(10, 11)}, 12),
        ("exp(x)", {"x": Input(12, 13), "places": 0}, 19),
    ],
)
def test_partition_bounds_include_stored_results(expression, options, width):
    f = em.compile(expression, **options, max_bits=width)
    assert f.bounds.strategy == "partition" and f.bounds.max_bits == width
    assert f == Plan.from_json(f.to_json())
    with pytest.raises(CompileError, match="max_bits"):
        em.compile(expression, **options, max_bits=width - 1)


def test_giant_fixed_results_refused_before_materialization():
    with pytest.raises(CompileError, match="max_bits"):
        em.compile("1e10000000000", places=2)
    with pytest.raises(CompileError, match="max_bits"):
        em.compile("pi", places=100_000)
    assert em.compile("1e10000000000", binary="f64")() == 0x7FF0000000000000


@pytest.mark.parametrize(
    "text", ["0", "-0", "+.00", "00.", "-.1", "1.20", "+002.3400000", "-10.0000"]
)
def test_decimal_spellings_agree_with_decimal(text):
    plan = em.compile("x", x=Input(-10, 10, places=2))
    assert plan(text) == plan(Decimal(text)) == Fraction(Decimal(text))


@pytest.mark.parametrize(
    "text", ["", ".", "+.", "+-1", "-+1", "1,2", "1 2", "1.0.0", "１２", "1e0", " 1", "1\n"]
)
def test_invalid_decimal_spellings(text):
    plan = em.compile("x", x=Input(-10, 10, places=2))
    with pytest.raises(InputError):
        plan(text)


def test_very_wide_compiled_decimal_and_artifact():
    import sys

    cap = sys.get_int_max_str_digits()
    huge = "9" * 5000 + ".001"
    plan = em.compile("x", x=Input("0", huge, places=3), places=3, max_bits=20000)
    assert plan(huge) == huge
    assert Plan.from_json(plan.to_json())(Decimal(huge)) == huge
    assert sys.get_int_max_str_digits() == cap


def test_exact_compiled_zero_and_negative_underflow():
    for binary, sign in [("f32", 1 << 31), ("f64", 1 << 63)]:
        f = em.compile("-x/2^1100", x=Input(0, 1), binary=binary)
        assert f("-0") == 0
        assert f(1) == sign
    g = em.compile("-x", x=Input(0, 1, places=3), places=2)
    assert g("0.00") == "0.00"
    assert g("0.001") == "-0.00"


def test_zero_partition_budget_requires_arithmetic(monkeypatch):
    def forbidden(*args):
        pytest.fail("arithmetic-only compilation tried to build a table")

    monkeypatch.setattr(compiler, "Cover", forbidden)
    f = em.compile("pi*x", x=Input(0, 1000), places=2, max_cases=0)
    assert f == Plan.from_json(f.to_json())
    with pytest.raises(CompileError, match="max_cases"):
        em.compile("sin(x)", x=Input(0, 1), places=3, max_cases=0)
