"""Shared graph identity, liveness, source transport, and historical artifacts."""

import json
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

import exactmath as em
from schanuel.compiler import _digest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "name,values,want",
    [("guard", (1, 3, 1), "0.50"), ("partition", (3,), "0.141"), ("proof", (7,), "7.00")],
)
def test_published_v1_format(name, values, want):
    raw = (FIXTURES / f"v1-{name}.json").read_text().strip()
    plan = em.Plan.from_json(raw)
    assert plan(*values) == want
    assert plan.to_json() == raw


def test_four_results_share_the_same_calculation():
    runs = []

    @em.function(
        price=em.Input(0, 100000, places=2),
        quantity=em.Input(1, 100),
        tax=em.Input(0, 1, places=4),
        places=2,
        max_steps=13,
        max_bits=50,
        max_cases=0,
    )
    def checkout(price, quantity, tax):
        runs.append(1)
        subtotal = price * quantity
        vat = round(subtotal * tax, 2)
        return {
            "subtotal": subtotal,
            "tax": vat,
            "total": subtotal + vat,
            "free_shipping": subtotal >= 50,
        }

    assert checkout.bounds.max_steps == 13
    assert checkout.output_names == ("subtotal", "tax", "total", "free_shipping")
    assert checkout.expression.splitlines() == [
        "@1 = (price * quantity)",
        "@2 = round((@1 * tax), 2)",
        "subtotal = @1",
        "tax = @2",
        "total = (@1 + @2)",
        "free_shipping = @1 >= 50",
    ]
    assert sum(step.op == "*" for step in checkout._steps) == 2
    for plan in checkout, em.Plan.from_json(checkout.to_json()):
        row = plan("19.99", 3, "0.075")
        assert row == {"subtotal": "59.97", "tax": "4.50", "total": "64.47", "free_shipping": True}
        row.clear()
        assert plan("1.00", 1, "0.005")["total"] == "1.00"
        assert plan("3.00", 1, "0.005")["total"] == "3.02"
        assert plan(100000, 100, 1)["total"] == "20000000.00"
    assert runs == [1]


def test_commutative_sharing_across_formulas_and_duplicates():
    outputs = {"later": "x*y", "first": "y*x", "twice": "x*y+y*x"}
    kwargs = {"x": em.Input(-10, 10), "y": em.Input(-10, 10), "max_cases": 0}
    plan = em.compile(outputs, **kwargs, max_steps=7)
    assert plan.output_names == tuple(outputs)
    assert plan(3, 4) == {"later": 12, "first": 12, "twice": 24}
    assert plan == em.Plan.from_json(plan.to_json())
    assert sum(step.op == "*" for step in plan._steps) == 1
    with pytest.raises(em.CompileError, match="max_steps"):
        em.compile(outputs, **kwargs, max_steps=6)


def test_many_named_fields_reuse_one_display_and_one_source_graph():
    @em.function(x=em.Input(0, 9), max_steps=500)
    def repeated(x):
        value = x
        for _ in range(50):
            value = value + value
        return {f"copy_{i}": value for i in range(200)}

    assert len(repeated.expression.splitlines()) == 250
    assert len(json.loads(repeated.to_json())["source"]["nodes"]) == 51
    assert em.Plan.from_json(repeated.to_json())(7) == {f"copy_{i}": 7 * 2**50 for i in range(200)}


def test_mixed_outputs_ignore_irrelevant_dimensions_and_charge_all_trees():
    outputs = {"a": "sin(x)", "b": "cos(x)", "balance": "money+1", "positive": "x>0"}
    options = {"x": em.Input(-2, 2), "money": em.Input(0, 10**20, places=2), "places": 4}
    plan = em.compile(outputs, **options, max_cases=10)
    assert plan.bounds.strategy == "mixed" and plan.bounds.cases == 10
    assert em.Plan.from_json(plan.to_json()) == plan
    assert plan.bounds.max_steps == len(plan._steps) + 2 * 3 + 4
    for i in range(-2, 3):
        assert plan(i, 2) == {
            "a": em.sin(i).to_fixed(4),
            "b": em.cos(i).to_fixed(4),
            "balance": "3.0000",
            "positive": i > 0,
        }
    with pytest.raises(em.CompileError, match="max_cases"):
        em.compile(outputs, **options, max_cases=9)
    with pytest.raises(em.CompileError, match="max_steps"):
        em.compile(outputs, **options, max_steps=plan.bounds.max_steps - 1)


@pytest.mark.parametrize("mode", list(em.Rounding))
def test_multiple_output_decisions_cannot_reuse_an_unqualified_coefficient(mode):
    f = em.compile(
        {"first": "pi*x", "scaled": "pi*x/1000+0.005", "small": "pi*x < 10", "tiny": "-x/2^1100"},
        x=em.Input(-(10**7), 10**7),
        binary="f64",
        mode=mode,
        max_bits=8192,
        max_cases=0,
    )
    g = em.Plan.from_json(f.to_json())
    for x in (-(10**7), -1, 0, 1, 3, 4, 10**7):
        got = g(x)
        assert got["first"] == (em.pi * x).to_f64_bits(mode)
        assert got["scaled"] == (em.pi * x / 1000 + em.Real("0.005")).to_f64_bits(mode)
        assert got["small"] is (em.pi * x < 10)
        assert got["tiny"] == em.Real(Fraction(-x, 2**1100)).to_f64_bits(mode)
    with pytest.raises(em.CompileError, match="places"):
        em.compile({"rational": "x", "other": "pi*x"}, x=em.Input(1, 3))


def test_guard_liveness_and_intermediate_cancellation():
    options = {"x": em.Input(-5, 5), "max_cases": 0}
    for expr in ["0*(1/x)", "(1/x)-(1/x)", "x/x", "(1/x)^0"]:
        with pytest.raises(em.CompileError, match="zero"):
            em.compile(expr, **options)
        plan = em.compile(expr, require="x!=0", **options)
        with pytest.raises(em.InputError):
            plan(0)
        assert all(step.op != "/" for step in plan._steps)
        assert plan(2) == em.parse(expr, x=2).rational


def test_mixed_guarded_group_and_nonuniform_denominators():
    spec = em.Input(-5, 5)
    f = em.compile(
        {"sum": "(x/y)+(y/x)", "poly": "x/y+1/2", "pos": "x/y>0", "s": "sin(x/y)"},
        x=spec,
        y=spec,
        require=["x!=0", "y!=0"],
        places=3,
    )
    assert em.Plan.from_json(f.to_json()) == f
    for x, y in product(range(-5, 6), repeat=2):
        if not x or not y:
            with pytest.raises(em.InputError):
                f(x, y)
            continue
        q = Fraction(x, y)
        assert f(x, y) == {
            "sum": em.Real(q + 1 / q).to_fixed(3),
            "poly": em.Real(q + Fraction(1, 2)).to_fixed(3),
            "pos": q > 0,
            "s": em.sin(q).to_fixed(3),
        }


def test_shared_linear_graph_and_partition_graph_take_linear_space():
    @em.function(x=em.Input(-1, 1), places=3, max_bits=512)
    def doubled(x):
        z = x * em.pi
        for _ in range(32):
            z = z + z
        return {"amt": z, "wave": em.sin(z)}

    assert doubled(1) == {"amt": (em.pi * 2**32).to_fixed(3), "wave": "0.000"}
    assert len(json.loads(doubled.to_json())["source"]["nodes"]) < 40
    assert em.Plan.from_json(doubled.to_json()) == doubled


def test_threaded_graph_reuse_is_deterministic():
    def run(x):
        plan = em.function(x=em.Input(-10, 10), require=lambda x: x != 0)(
            lambda x: {"square": x * x, "reciprocal": 1 / x}
        )
        return plan.to_json(), plan(x)

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(run, range(1, 9)))
    assert len({r[0] for r in rows}) == 1
    assert rows[2][1] == {"square": 9, "reciprocal": Fraction(1, 3)}


@pytest.mark.parametrize(
    "bad", [{}, {"bad-key": "x"}, {None: "x"}, {1: "x"}, {"bad": 5}, {"a": "x", "b": "1/x"}]
)
def test_bad_output_names_types_and_domains(bad):
    with pytest.raises(em.CompileError):
        em.compile(bad, x=em.Input(0, 1))


@pytest.mark.parametrize(
    "edit",
    [
        "dangling",
        "negative",
        "cycle",
        "boolean",
        "bad_input",
        "literal",
        "arity",
        "nested",
        "unknown",
        "dead",
        "duplicate",
    ],
)
def test_reject_malformed_serialized_graph_even_with_fresh_digest(edit):
    f = em.function(x=em.Input(1, 5))(lambda x: {"sum": x + 1, "test": x > 1})
    data = json.loads(f.to_json())
    data.pop("sha256")
    source = data["source"]
    nodes = source["nodes"]
    if edit == "dangling":
        source["outputs"][0][1] = 99
    if edit == "negative":
        nodes[2][2][0] = -1
    if edit == "cycle":
        nodes[2][2][0] = 2
    if edit == "boolean":
        nodes[2][2][0] = True
    if edit == "bad_input":
        nodes[0][1] = "pi"
    if edit == "literal":
        nodes[1][1] = "99+0"
    if edit == "arity":
        nodes[2][2].pop()
    if edit == "nested":
        nodes[2][0] = "<"
        nodes[3][2][0] = 2
    if edit == "unknown":
        nodes[2][0] = "arbitrary"
    if edit == "dead":
        nodes.append(["number", "1", []])
    if edit == "duplicate":
        source["outputs"][1][0] = "sum"
    data["sha256"] = _digest(data)
    with pytest.raises(em.CompileError):
        em.Plan.from_json(json.dumps(data))
