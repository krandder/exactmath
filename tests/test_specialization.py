"""The specialized Python evaluator must agree with the register interpreter."""

from fractions import Fraction
from itertools import product

import pytest

import exactmath as em
from schanuel import _runtime, compiler
from schanuel._runtime import execute


def reference(plan, *ticks):
    registers = execute(plan._steps, ticks)
    if plan.output_names:
        return {r.name: r.get(registers, ticks) for r in plan._results}
    return plan._results[0].get(registers, ticks)


@pytest.mark.parametrize("settings", [{}, {"places": 2}, {"binary": "f32"}, {"binary": "f64"}])
@pytest.mark.parametrize("mode", list(em.Rounding))
def test_operators_against_register_interpreter(settings, mode):
    outputs = {
        "mix": "round((x-y)*x/y,2)+ceil(x)-floor(y)",
        "signed": "-(x/y)",
        "negative": "round(13*x,-1)",
        "max": "max(x+1/3,abs(y))",
        "min": "min(x/y,x)",
        "sum": "x+y",
        "diff": "x-y",
        "unequal": "x/y-1/3",
        "compare": "x>y",
        "test": "sqrt(x*x+1)<=y",
    }
    if settings:
        outputs.update(distance="hypot(x,y)", cut="pi*x+2*y", table="sin(x)")
    plan = em.compile(
        outputs,
        x=em.Input(-1, 1, places=1),
        y=em.Input(-1, 1, places=1),
        require=["y!=0", "x/y<=5"],
        mode=mode,
        max_cases=512,
        **settings,
    )
    for x, y in product(range(-10, 11), repeat=2):
        args = Fraction(x, 10), Fraction(y, 10)
        try:
            expected = reference(plan, x, y)
        except em.InputError as problem:
            with pytest.raises(em.InputError) as exc:
                plan(*args)
            assert str(exc.value) == str(problem)
        else:
            assert plan(*args) == expected


@pytest.mark.parametrize("symbol", ["=", "!=", "<", "<=", ">", ">="])
def test_distance_comparators_and_ties(symbol):
    plan = em.compile(f"sqrt(x) {symbol} y", x=em.Input(0, 10), y=em.Input(-5, 5))
    for x, y in product(range(11), range(-5, 6)):
        assert plan(x, y) is reference(plan, x, y)


def test_nothing_rebuilds_or_dispatches_at_request_time(monkeypatch):
    p = em.compile({"answer": "round(x/3,2)", "test": "sin(x)>0"}, x=em.Input(0, 5), places=2)
    q = em.Plan.from_json(p.to_json())

    def forbidden(*a, **kw):
        pytest.fail("unexpected runtime compiler, solver or instruction interpreter")

    monkeypatch.setattr(compiler, "specialize", forbidden)
    monkeypatch.setattr(compiler, "_build", forbidden)
    monkeypatch.setattr(_runtime, "execute", forbidden)
    monkeypatch.setattr(em.Real, "decide", forbidden)
    monkeypatch.setattr(em.Real, "sign", forbidden)
    for plan in p, q:
        assert plan(1) == {"answer": "0.33", "test": True}
        assert plan.batch([0, 1]) == [
            {"answer": "0.00", "test": False},
            {"answer": "0.33", "test": True},
        ]


def test_source_and_field_names_stay_out_of_compiled_code():
    q = em.compile(
        {"class": "value*2", "return": "value=3"}, value=em.Input(0, 10), require="value>0"
    )
    assert q(3) == {"class": 6, "return": True}
    assert "value" not in q._evaluate.__code__.co_names
    assert "class" not in q._evaluate.__code__.co_names
    assert "value>0" not in q._evaluate.__code__.co_consts
    with pytest.raises(em.InputError, match="value>0"):
        q(0)


def test_huge_constants_are_data_and_do_not_touch_python_decimal_limits():
    value = "1" + "0" * 6000
    q = em.compile(f"x*{value}", x=em.Input(-2, 2), max_bits=21000)
    assert q(-2) == -2 * 10**6000
    assert q.audit() == em.audit_budget(q.to_json())
    assert em.Plan.from_json(q.to_json())(1) == 10**6000
