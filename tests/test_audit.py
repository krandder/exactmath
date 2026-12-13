"""Tampering, standalone checking, and the deliberate boundary of the safety audit."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import exactmath as em
from schanuel import _audit, compiler
from schanuel.compiler import _digest


def pack(data):
    data.pop("sha256", None)
    data["sha256"] = _digest(data)
    return json.dumps(data)


def rejected(data):
    raw = pack(data)
    with pytest.raises(em.AuditError):
        em.audit_budget(raw)
    with pytest.raises(em.CompileError):
        em.Plan.from_json(raw)


def guarded():
    return em.compile(
        {"share": "x/y", "legal": "x/y>=1"},
        x=em.Input(-10, 10),
        y=em.Input(-3, 3),
        require="y!=0",
        places=2,
    )


@pytest.mark.parametrize(
    "edit",
    [
        "width",
        "steps",
        "limits",
        "input",
        "scale",
        "order",
        "guard",
        "unknown",
        "negative",
        "forward",
        "round",
        "predicate",
        "mode",
        "root",
        "missing",
        "numeric",
        "constant",
    ],
)
def test_straight_line_mutations(edit):
    data = json.loads(guarded().to_json())
    steps = data["program"]["steps"]
    outputs = data["program"]["outputs"]
    op = {s[0]: i for i, s in enumerate(steps)}
    if edit == "width":
        data["bounds"]["max_bits"] -= 1
    if edit == "steps":
        data["bounds"]["max_steps"] -= 1
    if edit == "limits":
        data["limits"][1] = 0
    if edit == "input":
        steps[0][1] = "0x1"
    if edit == "scale":
        steps[0][2] = "0xa"
    if edit == "order":
        steps[op["guard"]], steps[op["/"]] = steps[op["/"]], steps[op["guard"]]
    if edit == "guard":
        steps[op["guard"]][3] = "x>0"
    if edit == "unknown":
        steps[op["/"]][0] = "run"
    if edit == "negative":
        steps[op["/"]][1] = "-0x1"
    if edit == "forward":
        steps[op["/"]][2] = hex(op["/"])
    if edit == "round":
        outputs[0][2] = 8
    if edit == "predicate":
        steps[op["/"]][2] = hex(op["!="])
    if edit == "mode":
        outputs[0][3] = "arbitrary"
    if edit == "root":
        outputs[0][4] = True
    if edit == "missing":
        steps.pop(op["guard"])
    if edit == "numeric":
        outputs[1][5] = 0
    if edit == "constant":
        steps[2][2] = "0x0"
    rejected(data)


@pytest.mark.parametrize(
    "edit", ["axis", "cut", "leaf", "digits", "exclude", "depth", "cases", "strategy", "bogus"]
)
def test_tree_mutations(edit):
    plan = em.compile("sin(x)", x=em.Input(-2, 2), places=3)
    data = json.loads(plan.to_json())
    tree = data["program"]["outputs"][0][-1]
    leaf = tree
    while len(leaf) > 1:
        leaf = leaf[2]
    if edit == "axis":
        tree[0] = True
    if edit == "cut":
        tree[1] = "0x2"
    if edit == "leaf":
        leaf[0] = "12345.000"
    if edit == "digits":
        leaf[0] = "0.00"
    if edit == "exclude":
        leaf[0] = None
    if edit == "depth":
        data["bounds"]["max_steps"] -= 1
    if edit == "cases":
        data["bounds"]["cases"] -= 1
    if edit == "strategy":
        data["bounds"]["strategy"] = "arithmetic"
    if edit == "bogus":
        tree.append([])
    rejected(data)


@pytest.mark.parametrize(
    "expr,options",
    [
        ("x^(-1)", {"require": "x!=0"}),
        ("x>pi", {}),
        ("sqrt(x)", {"require": "x>=0", "places": 2}),
        ("x^3-2*x", {"binary": "f64"}),
        ("hypot(x,1)", {"binary": "f32"}),
        ("log(x)<2", {"require": "x>0"}),
        ("sin(x)", {"require": "x>=0", "places": 6}),
        ("sin(x) >= 0", {}),
        ("sin(x)", {"binary": "f32"}),
        ("2^x", {}),
        ("x+round(x/3,-1)", {}),
        ("abs(x)-ceil(x/2)", {}),
        ("max(x,2)-min(x,3)", {}),
        ("exp(x)>-1", {}),
    ],
)
def test_standalone_report_has_the_same_or_tighter_bounds(expr, options):
    p = em.compile(expr, x=em.Input(-4, 4), **options)
    a = em.audit_budget(p.to_json())
    assert a == p.audit()
    assert a.max_bits <= p.bounds.max_bits
    assert a.max_steps == p.bounds.max_steps and a.cases == p.bounds.cases
    assert len(a.instructions) == len(p._steps) + 1
    assert max(s.bits for s in a.instructions) == a.max_bits


def test_unproved_same_denominator_optimization_and_negative_root():
    data = json.loads(em.compile("x+y", x=em.Input(0, 10), y=em.Input(0, 10, places=2)).to_json())
    data["program"]["steps"][-1][0] = "add_same"
    rejected(data)
    data = json.loads(em.compile("sqrt(x)", x=em.Input(0, 10), places=2).to_json())
    data["inputs"][0][1] = "-1"
    rejected(data)


def test_altered_result_can_pass_budget_but_fails_source_replay():
    plan = em.compile("sin(x)", x=em.Input(1, 1), places=2)
    data = json.loads(plan.to_json())
    data["program"]["outputs"][0][-1][0] = "0.00"
    raw = pack(data)
    assert em.audit_budget(raw) == plan.audit()
    with pytest.raises(em.CompileError, match="does not match"):
        em.Plan.from_json(raw)


def test_no_solver_or_compiler_is_needed(monkeypatch, tmp_path):
    p = guarded()
    text = p.to_json()
    monkeypatch.setattr(compiler, "_build", lambda *a, **kw: pytest.fail("source replay"))
    monkeypatch.setattr(em.Real, "sign", lambda *a: pytest.fail("solver"))
    assert em.audit_budget(text.encode()) == p.audit()
    path = tmp_path / "plan.json"
    path.write_text(text)
    script = Path(_audit.__file__)
    proc = subprocess.run(
        [sys.executable, "-I", "-S", str(script), str(path)],
        check=True,
        text=True,
        capture_output=True,
    )
    assert "Arithmetic checked" in proc.stdout and "require full replay" in proc.stdout
    path.write_text("{}")
    assert (
        subprocess.run(
            [sys.executable, "-I", "-S", str(script), str(path)], check=False, capture_output=True
        ).returncode
        == 2
    )


@pytest.mark.parametrize(
    "s", ["{}", "[1,2]", '{"a":2,"a":4}', '{"format":"exactmath-plan-v2"}', b"\xff"]
)
def test_standalone_rejects_bad_json(s):
    with pytest.raises(em.AuditError):
        em.audit_budget(s)


def test_every_plan_is_checked_at_build_and_full_replay(monkeypatch):
    text = guarded().to_json()

    def broken(_):
        raise em.AuditError("test fault")

    monkeypatch.setattr(compiler, "check_program", broken)
    for f in [guarded, lambda: em.Plan.from_json(text)]:
        with pytest.raises(em.CompileError, match="test fault") as fail:
            f()
        assert fail.value.diagnostic.code == "audit"


def test_standalone_enforces_the_consumers_budget_and_guard_is_not_a_result():
    plan = guarded()
    raw = plan.to_json()
    p = plan.bounds
    assert (
        em.audit_budget(raw, max_steps=p.max_steps, max_bits=p.max_bits, max_cases=0)
        == plan.audit()
    )
    for limit in [
        {"max_steps": 0},
        {"max_bits": p.max_bits - 1},
        {"max_steps": True},
        {"max_cases": -1},
    ]:
        with pytest.raises(em.AuditError):
            em.audit_budget(raw, **limit)
    data = json.loads(raw)
    guard = next(i for i, step in enumerate(data["program"]["steps"]) if step[0] == "guard")
    data["program"]["outputs"][1][5] = guard
    rejected(data)


def test_refuse_stored_nan_and_bad_fraction_denominators():
    plan = em.compile("sin(x)", x=em.Input(1, 1), binary="f32")
    data = json.loads(plan.to_json())
    data["program"]["outputs"][0][-1][0] = hex(0x7F800001)
    rejected(data)
    data = json.loads(em.compile("2^x", x=em.Input(-3, -3)).to_json())
    data["program"]["outputs"][0][-1][0][1] = "0x0"
    rejected(data)


def test_details_identify_reused_registers_and_final_lookups():
    p = em.compile(
        {
            "a": "min(x,y)",
            "b": "round(x/2,1)",
            "c": "sqrt(x²+y²)",
            "d": "sin(x)",
            "e": "hypot(x,y) < y",
        },
        x=em.Input(-2, 2),
        y=em.Input(-3, 3),
        places=2,
    )
    text = p.explain(details=True)
    assert "min(#1, #2)" in text and "emit c from √#" in text and "lookup d" in text
    assert "round #" in text and " < #" in text
    assert "1 bit " in text
    assert "to 1 place " in text and "constant 2" in text


def test_explain_intermediate_scales_and_readable_input_errors():
    f = em.compile("round(x/3, -2) + 1/2", x=em.Input(1, 500))
    details = f.explain(details=True)
    assert "to nearest 100" in details and "constant 1/2" in details
    with pytest.raises(em.InputError, match="whole number between 1 and 500"):
        f("1.1")
    with pytest.raises(em.InputError, match=r"at most 1 decimal place\."):
        em.Input(0, 1, places=1).read("price", "0.15")
