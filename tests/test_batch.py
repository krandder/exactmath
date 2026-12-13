from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from fractions import Fraction
from itertools import count

import pytest

import exactmath as em


def checkout():
    return em.compile(
        {"total": "price+round(price*tax,2)", "tax": "round(price*tax,2)", "large": "price>=50"},
        price=em.Input(0, 1000, places=2),
        tax=em.Input(0, 1, places=4),
        places=2,
    )


def test_prepare_a_batch_before_consuming_data():
    plan = checkout()
    limit = 100 * plan.bounds.max_steps
    batch = plan.for_batch(100, max_steps=limit, max_cases=0)
    assert isinstance(batch, em.BatchPlan) and batch.bounds.max_steps == limit
    assert batch.bounds.max_bits == plan.bounds.max_bits
    with pytest.raises(em.CompileError, match="max_steps") as fail:
        plan.for_batch(100, max_steps=limit - 1)
    assert fail.value.diagnostic.needed == limit
    rows = [["19.99", "0.075"], {"tax": Decimal(".005"), "price": 3}, (50, 0)]
    expected = [
        {"total": "21.49", "tax": "1.50", "large": False},
        {"total": "3.02", "tax": "0.02", "large": False},
        {"total": "50.00", "tax": "0.00", "large": True},
    ]
    assert batch(iter(rows)) == plan.batch(rows) == expected
    assert plan.for_batch(0, max_steps=0)([]) == []
    with pytest.raises(em.InputError, match="Row 1"):
        plan.for_batch(0)(rows)
    assert em.Plan.from_json(plan.to_json()).batch(rows) == expected


def test_stream_sees_at_most_one_extra_row_and_never_calls_the_math_on_it():
    f = em.compile("x+1", x=em.Input(0, 3))
    iterator = count()
    with pytest.raises(em.InputError, match="max_rows"):
        f.batch(iterator)
    with pytest.raises(em.InputError, match="At most 4") as fail:
        f.batch(iterator, max_rows=4)
    assert fail.value.row == 5 and next(iterator) == 5
    assert f.batch([1, 2, {"x": 3}, (0,)]) == [2, 3, 4, 1]


@pytest.mark.parametrize("bad", [None, (), [0, 0], {"wrong": 0}, {1: 1}, 1.2, 4])
def test_row_errors(bad):
    f = em.compile("x", x=em.Input(0, 3))
    with pytest.raises(em.InputError, match="Row 2") as fail:
        f.batch([0, bad, 1])
    assert fail.value.row == 2


@pytest.mark.parametrize("bad", [True, -1, 1.5, None, "5"])
def test_invalid_row_caps(bad):
    with pytest.raises(em.CompileError, match="max_rows"):
        checkout().for_batch(bad)


@pytest.mark.parametrize("bad", ["100", {"price": 10}, None, b"10"])
def test_batch_expects_a_collection(bad):
    with pytest.raises(em.InputError):
        checkout().for_batch(2)(bad)


def test_guarded_errors_are_numbered_but_a_plan_has_no_row_state():
    plan = em.compile(
        "bill/guests", bill=em.Input(0, 99), guests=em.Input(0, 10), require="guests>0"
    )
    batch = plan.for_batch(2)
    with pytest.raises(em.InputError, match="Row 2.*guests>0") as err:
        batch([(4, 2), (3, 0)])
    assert err.value.row == 2
    with pytest.raises(em.InputError, match="tuple or dictionary"):
        batch([2])
    with pytest.raises(em.InputError) as error:
        plan(4, 0)
    assert error.value.row is None
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda i: batch([(i, 3)]), range(50)))
    assert results == [[Fraction(i, 3)] for i in range(50)]


def test_trees_and_proofs_are_counted_once():
    f = em.compile({"a": "sin(x)", "b": "pi*x"}, x=em.Input(0, 10), places=4)
    batch = f.for_batch(11)
    assert batch.bounds.max_steps == 11 * f.bounds.max_steps
    assert batch.bounds.cases == f.bounds.cases > 1
    assert batch.bounds.proofs == f.bounds.proofs
    assert batch(range(11)) == [f(i) for i in range(11)]
    zero = em.compile("1/3")
    assert zero.batch([(), {}, []]) == [Fraction(1, 3)] * 3


def test_structured_diagnostic_with_replayable_witness_and_fix():
    specs = {"bill": em.Input(0, 100, places=2), "people": em.Input(0, 10)}
    expr = {"unchanged": "bill", "share": "bill/people"}
    report = em.analyze(expr, inputs=specs, places=2, require="bill>0")
    assert not report.ok and report.plan is None
    issue = report.issue
    assert issue.code == "domain" and issue.output == "share" and issue.expression == "people"
    assert issue.example["people"] == "0" and Decimal(issue.example["bill"]) > 0
    assert 'require="people != 0"' in issue.suggestion
    assert "Failing input" in report.explain()
    with pytest.raises((em.DomainError, ZeroDivisionError)):
        em.parse(expr["share"], **issue.example)
    good = em.analyze(expr, inputs=specs, places=2, require=["bill>0", "people>0"])
    assert good.ok and good.issue is None and good.explain() == good.plan.explain()
    assert good.plan(10, 3) == {"unchanged": "10.00", "share": "3.33"}


def test_no_counterexample_for_an_inconclusive_domain_or_a_budget():
    options = {"x": em.Input(-3, 3)}
    invalid = em.analyze("1/(x^2-2)", **options, max_cases=0)
    assert invalid.issue.code == "unproved" and invalid.issue.example is None
    assert "Failing" not in invalid.explain()
    complete = em.compile("1/(x^2-2)", **options, max_cases=7)
    assert complete.bounds.strategy == "partition"
    assert em.Plan.from_json(complete.to_json()) == complete
    for x in range(-3, 4):
        assert complete(x) == em.parse("1/(x^2-2)", x=x).rational == Fraction(1, x * x - 2)
    for expr, kwargs, setting in [
        ("x+1", {"max_steps": 2}, "max_steps"),
        ("x^4", {"max_bits": 3}, "max_bits"),
        ("sin(x)", {"places": 2, "max_cases": 0}, "max_cases"),
        ("sin(x)", {"places": 2, "max_cases": 1}, "max_cases"),
    ]:
        issue = em.analyze(expr, **options, **kwargs).issue
        assert issue.code == "budget" and issue.setting == setting and issue.example is None
    assert em.analyze({"bad_total": "x+"}, **options).issue.output == "bad_total"


@pytest.mark.parametrize(
    "expr,require,active",
    [
        ("1/(x-2)", "x>2", 3),
        ("1/(x+2)", "x< -2", -3),
        ("sqrt(x-2)", "x>=2", 2),
        ("sqrt(-x-2)", "x<=-2", -3),
        ("1/(x-2)", "x=3", 3),
        ("1/(x-2)", "x>1.5", None),
    ],
)
def test_grid_aware_refinement(expr, require, active):
    a = em.analyze(expr, x=em.Input(-10, 10), require=require, places=3, max_cases=0)
    if active is None:
        assert a.issue.code == "domain" and a.issue.example == {"x": "2"}
    else:
        assert a.ok
        assert a.plan(active) == em.parse(expr, x=active).to_fixed(3)
        with pytest.raises(em.InputError):
            a.plan(0)


def test_grid_equality_and_contradictory_guards():
    for guards in ["x=1.5", ("x<0", "x>=0"), ("x>0", "x<1")]:
        issue = em.analyze("x", x=em.Input(-100, 100), require=guards).issue
        assert issue.code == "empty" and issue.example is None


@pytest.mark.parametrize(
    "guards,relation",
    [
        (("start<=middle", "middle<end"), lambda x, y, z: x <= y < z),
        (("middle<=end", "start<middle"), lambda x, y, z: x < y <= z),
        (("middle=start", "middle<end"), lambda x, y, z: x == y < z),
        (("end-start<5", "middle>=start", "end>middle"), lambda x, y, z: z - x < 5 and x <= y < z),
    ],
)
def test_guards_prove_a_transitive_strict_order(guards, relation):
    spec = em.Input(-3, 3)
    plan = em.compile(
        {"rate": "1/(end-start)", "distance": "sqrt(end-start)"},
        start=spec,
        middle=spec,
        end=spec,
        require=guards,
        places=3,
        max_cases=0,
    )
    assert em.audit_budget(plan.to_json()) == plan.audit()
    for x in range(-3, 4):
        for y in range(-3, 4):
            for z in range(-3, 4):
                if relation(x, y, z):
                    assert plan(x, y, z) == {
                        "rate": em.Real(Fraction(1, z - x)).to_fixed(3),
                        "distance": em.sqrt(z - x).to_fixed(3),
                    }
                else:
                    with pytest.raises(em.InputError):
                        plan(x, y, z)


@pytest.mark.parametrize(
    "guards",
    [
        ("x^2<=x+0", "x+0<x^2"),
        ("x<=y", "y<=z", "z<x"),
        ("x=y", "y=z", "z!=x"),
        ("x!=y", "y>=z", "z>=x", "x>=y"),
    ],
)
def test_an_empty_contract_is_explained_before_codegen(guards):
    spec = em.Input(-10, 10)
    req = em.analyze("x", x=spec, y=spec, z=spec, require=guards)
    assert req.issue.code == "empty" and req.issue.expression == guards[-1]


def test_zero_and_reverse_differences_from_guard_paths():
    spec = em.Input(-10, 10)
    plan = em.compile(
        {"positive": "1/x", "negative": "1/(-x)", "gap": "1/(y-x)"},
        x=spec,
        y=spec,
        require=("x>y", "y>=0"),
    )
    assert plan(4, 2) == {
        "positive": Fraction(1, 4),
        "negative": Fraction(-1, 4),
        "gap": Fraction(-1, 2),
    }
    with pytest.raises(em.InputError):
        plan(0, -1)
    with pytest.raises(em.CompileError, match="may be zero"):
        em.compile("1/x", x=spec, y=spec, require=("x>=y", "y>=0"))


def test_constant_domain_failure_supplies_a_valid_input_even_after_guards():
    a = em.analyze({"bad": "1/0", "good": "x"}, x=em.Input(-5, 5), require="x>0")
    assert a.issue.code == "domain" and a.issue.output == "bad" and int(a.issue.example["x"]) > 0


@pytest.mark.parametrize(
    "guards",
    [
        ("x-0.1=round(x*4)", "x*0>x-0.1"),
        ("0.3!=x", "0.3<=x"),
    ],
)
def test_grid_refinement_rechecks_prior_comparisons(guards):
    issue = em.analyze("x", x=em.Input("-0.3", "0.3", places=1), require=guards).issue
    assert issue.code == "empty"


def test_rounding_and_open_bounds_across_guard_edges():
    spec = em.Input("-0.3", "0.3", places=1)
    p = em.compile(
        "1/((x+y)/2+x+0.1)", x=spec, y=spec, require=("0>(x+y)/2", "(x+y)/2>=x+0.1"), max_cases=0
    )
    assert p("-0.3", "0.1") == Fraction(-10, 3)
    assert em.audit_budget(p.to_json()) == p.audit()


def test_an_inconclusive_arithmetic_check_can_still_discover_a_true_failure():
    # A root outside the bounded witness samples is found by exhaustive cover.
    params = {"x": em.Input(0, 36)}
    result = em.analyze("1/(x^2-49)", **params, max_cases=37)
    assert result.issue.code == "domain" and result.issue.example == {"x": "7"}
