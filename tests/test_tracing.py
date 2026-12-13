import doctest
import math
from decimal import Decimal
from fractions import Fraction

import pytest

import exactmath as em
from exactmath import CompileError, Input, InputError, Plan
from schanuel import tracing


def test_doc_example():
    failures, n = doctest.testmod(tracing)
    assert not failures and n >= 2


def test_runs_once_and_preserves_argument_order():
    calls = []

    @em.function(tax=Input(0, 1, places=4), price=Input(0, 1000, places=2), places=2)
    def total(price, tax):
        calls.append("traced")
        return price * (1 + tax)

    assert isinstance(total, Plan)
    assert calls == ["traced"]
    assert total("19.99", "0.075") == "21.49"
    assert total(tax="0.1", price=20) == "22.00"
    assert Plan.from_json(total.to_json())(10, 0) == "10.00"
    assert calls == ["traced"]


def test_arithmetic_and_functions():
    @em.function(x=Input(-10, 10), y=Input(-10, 10), places=3)
    def distance(x, y):
        return em.sqrt(x * x + y * y)

    assert distance(3, 4) == "5.000"

    @em.function(radius=Input(0, 10**6, places=2), places=4)
    def area(radius):
        return em.pi * radius**2

    assert area(10) == "314.1593"

    @em.function(x=Input(1, 10**10))
    def identity(x):
        return em.log(em.exp(x)) == x

    assert identity(999) is True

    @em.function(start=Input(-10, 10), end=Input(-10, 10), require="end > start")
    def reciprocal(start, end):
        return 1 / (end - start)

    assert reciprocal(2, 5) == Fraction(1, 3)
    with pytest.raises(InputError):
        reciprocal(2, 2)


@pytest.mark.parametrize(
    "fn,expected",
    [
        (lambda x: x + 2, 5),
        (lambda x: 8 - x, 5),
        (lambda x: 2 * x, 6),
        (lambda x: x / 2, Fraction(3, 2)),
        (lambda x: x**2, 9),
        (lambda x: (-2) ** x, -8),
        (lambda x: -x, -3),
        (lambda x: +x, 3),
        (lambda x: abs(-x), 3),
        (lambda x: x + Fraction(1, 7), Fraction(22, 7)),
        (lambda x: x - Decimal("0.5"), Fraction(5, 2)),
        (lambda x: x * em.Real("0.5"), Fraction(3, 2)),
        (lambda x: x != 3, False),
        (lambda x: 2 < x, True),
        (lambda x: x <= 3, True),
        (lambda x: x >= 3, True),
        (lambda x: x < 4, True),
        (lambda x: em.root(x, 1), 3),
        (lambda x: em.log(9, x) == 2, True),
        (lambda x: round(x / 2), 2),
    ],
)
def test_python_operators(fn, expected):
    f = em.function(x=Input(2, 4))(fn)
    assert f(3) == expected


@pytest.mark.parametrize(
    "fn",
    [
        lambda x: x * 0.75,
        lambda x: 1 if x else 2,
        lambda x: 0 < x < 4,
        lambda x: math.sqrt(x),
        lambda x: x * "2+2",
        lambda x: x is None,
        lambda x: int(x),
        lambda x: x % 2,
        lambda y: y,
        lambda x=2: x,
    ],
)
def test_reject_ambiguous_python(fn):
    with pytest.raises(CompileError):
        em.function(x=Input(1, 5))(fn)


@pytest.mark.parametrize(
    "fn,expected",
    [
        (lambda x: em.pi > x, True),
        (lambda x: em.pi >= x, True),
        (lambda x: em.pi <= x, False),
        (lambda x: em.pi < x, False),
        (lambda x: em.pi == x, False),
        (lambda x: em.pi != x, True),
        (lambda x: em.Real(3) == x, True),
        (lambda x: em.Real(3) != x, False),
        (lambda x: (-x) ** 2, 9),
        (lambda x: -(x**2), -9),
        (lambda x: (-x) * (-x), 9),
        (lambda x: (x + x) ** 2, 36),
        (lambda x: x / (x / (x + 2)), 5),
        (lambda x: x + "1e-5", Fraction(300001, 100000)),
        (lambda x: math.ceil(x / 2), 2),
        (lambda x: math.floor(x / 2), 1),
    ],
)
def test_grouping_and_reflected_comparisons(fn, expected):
    plan = em.function(x=Input(1, 4))(fn)
    assert plan(3) == expected
    assert Plan.from_json(plan.to_json())(3) == expected


@pytest.mark.parametrize(
    "c",
    [
        em.sqrt(2),
        -em.pi / 4,
        em.log(2) + em.log(3) - em.log(6),
        em.atan("0.5") + em.atan(Fraction(1, 3)),
        em.exp(-em.pi),
        em.cos(1) * em.sin(2) ** 3,
        em.root(Fraction(4, 7), 3),
    ],
)
def test_closed_real_coefficients(c):
    f = em.function(x=Input(-1000, 1000), places=5, max_cases=1)(lambda x: c * x)
    for x in (-1000, -7, 0, 3, 1000):
        assert f(x) == (x * c).to_fixed(5)
    assert Plan.from_json(f.to_json()) == f


@pytest.mark.parametrize(
    "fn",
    [
        lambda x: (x == 1) + 2,
        lambda x: 3 / (x > 1),
        lambda x: -(x < 1),
        lambda x: +(x < 1),
        lambda x: (x > 1) == (x < 4),
        lambda x: abs(x > 1),
        lambda x: em.log(x, x > 1),
        lambda x: em.sqrt(x < 5),
        lambda x: 1 / 0,
    ],
)
def test_no_predicate_in_an_arithmetic_expression(fn):
    with pytest.raises(CompileError):
        em.function(x=Input(1, 5))(fn)


def test_callable_requirements_accept_a_subset_of_named_arguments():
    seen = []

    def nonzero(people):
        seen.append("checked")
        return people != 0

    @em.function(
        amount=Input(0, 100),
        people=Input(0, 10),
        require=[nonzero, lambda people, amount: amount / people <= 20],
        places=2,
    )
    def share(amount, people):
        return amount / people

    for plan in (share, Plan.from_json(share.to_json())):
        assert plan(100, 5) == "20.00"
        with pytest.raises(InputError):
            plan(100, 4)
        with pytest.raises(InputError):
            plan(50, 0)
    assert seen == ["checked"]


@pytest.mark.parametrize("condition", [lambda y: y > 0, lambda x: x + 1, True, [None]])
def test_invalid_requirements(condition):
    with pytest.raises(CompileError):
        em.function(x=Input(0, 2), require=condition)(lambda x: x)


def test_no_arguments_or_conflicting_inputs():
    @em.function(places=3)
    def arc():
        return em.pi / 4

    assert arc() == "0.785"
    with pytest.raises(CompileError, match="only once"):
        em.function(x=Input(1, 5), inputs={"x": Input(1, 2)})


def test_repeated_squaring_stays_compact():
    @em.function(x=Input(-1, 1))
    def power(x):
        for _ in range(40):
            x = x * x
        return x

    assert power(-1) == 1
    assert len(power.expression) < 250
    assert power.bounds.max_steps <= 42


def test_shared_trace_avoids_exponential_expansion():
    @em.function(x=Input(-1, 1), max_steps=3)
    def shared(x):
        for _ in range(60):
            x = x - x
        return x

    assert shared(1) == shared(-1) == 0
    assert len(shared.to_json()) < 4000
    assert Plan.from_json(shared.to_json()) == shared
