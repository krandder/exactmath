import io
import json
import sys

import pytest

import exactmath as em
from schanuel.cli import exactmath_main as main


def test_build_check_and_run_with_a_separate_budget(tmp_path, capsys):
    options = [
        "compile",
        "price*(1+tax)",
        "--input",
        "price",
        "0",
        "100000",
        "2",
        "--input",
        "tax",
        "0",
        "1",
        "4",
        "--places",
        "2",
        "--max-steps",
        "8",
        "--max-bits",
        "64",
    ]
    assert main(options) == 0
    raw = capsys.readouterr().out
    plan = em.Plan.from_json(raw)
    assert plan.grid_size == 100_010_010_001
    plan.check_budget(max_steps=6, max_bits=45, max_cases=0)
    for invalid in ({"max_cases": -1}, {"max_steps": True}, {"max_steps": 5}, {"max_bits": 44}):
        with pytest.raises(em.CompileError):
            plan.check_budget(**invalid)
    path = str(tmp_path / "checkout.json")
    (tmp_path / "checkout.json").write_text(raw)
    assert main(["check", path, "--max-steps", "6", "--max-cases", "0"]) == 0
    report = capsys.readouterr().out
    assert "price*(1+tax)" in report and "6 plan steps" in report and "45-bit" in report
    assert "0.0000" in report and "1.0000" in report and "2 decimal places" in report
    assert main(["check", path, "--max-steps", "5"]) == 2
    assert "max_steps=5" in capsys.readouterr().err
    assert main(["run", path, "tax=0.075", "price=19.99"]) == 0
    assert capsys.readouterr().out == "21.49\n"
    for args in (["price=0.111", "tax=0"], ["tax=0", "tax=1"], ["tax", "price=0"], ["price=1"]):
        assert main(["run", path, *args]) == 2
        assert capsys.readouterr().err


@pytest.mark.parametrize(
    "expr,options,want",
    [
        ("-x", [], "-1"),
        ("-x/3", [], "-1/3"),
        ("x>0", [], "Yes"),
        ("x>1", [], "No"),
        ("x", ["--binary", "f32"], "0x3f800000"),
        ("x", ["--binary", "f64"], "0x3ff0000000000000"),
        ("x/3", ["--places", "3", "--mode", "toward-positive"], "0.334"),
    ],
)
def test_stdin_run(expr, options, want, capsys, monkeypatch):
    assert main(["compile", expr, "--input", "x", "-2", "2", "0", *options]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO(capsys.readouterr().out))
    assert main(["run", "-", "x=1"]) == 0
    assert capsys.readouterr().out == want + "\n"


def test_worker_and_replay(tmp_path, capsys):
    timeout = ["--timeout", "30"]
    assert (
        main(
            [
                "compile",
                "x+(log(2)+log(3)-log(6))",
                "--input",
                "x",
                "-2",
                "2",
                "0",
                "--require",
                "x>0",
                *timeout,
            ]
        )
        == 0
    )
    result = capsys.readouterr().out
    assert json.loads(result)["proofs"]
    path = tmp_path / "saved.json"
    path.write_text(result)
    assert main(["check", str(path), *timeout]) == 0
    assert "Require x>0" in capsys.readouterr().out
    assert main(["run", str(path), *timeout, "x=2"]) == 0
    assert capsys.readouterr().out == "2\n"
    assert main(["run", str(path), "x=-1", *timeout]) == 2
    assert "x>0" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args,err",
    [
        (["compile", "pi", "--places", "3", "--timeout", "0.000001"], "Time limit"),
        (["compile", "0", "--timeout", "nan"], "finite"),
        (["compile", "0", "--timeout", "-1"], "positive"),
        (["compile", "0", "--timeout", "inf"], "finite"),
        (
            ["compile", "x", "--input", "x", "0", "1", "1", "--input", "x", "0", "1", "0"],
            "only once",
        ),
        (["compile", "x", "--input", "x", "0", "1", "2.1"], "range"),
        (["compile", "1/x", "--input", "x", "-1", "1", "0"], "may be zero"),
        (["compile", "x^100", "--input", "x", "0", "10000", "0", "--max-bits", "8"], "max_bits"),
        (["check", "missing-plan-file-does-not-exist.json"], "missing-plan-file"),
    ],
)
def test_no_artifact_on_error(args, err, capsys):
    assert main(args) == 2
    output = capsys.readouterr()
    assert not output.out and err in output.err


def test_check_partition_budget_and_tampering(capsys, monkeypatch):
    p = em.compile("atan(x)+1>2", x=em.Input(0, 10))
    assert p.bounds.cases > 1
    with pytest.raises(em.CompileError, match="max_cases"):
        p.check_budget(max_cases=1)
    monkeypatch.setattr(sys, "stdin", io.StringIO(p.to_json().replace("atan", "exp")))
    assert main(["check", "-"]) == 2
    assert "checksum" in capsys.readouterr().err
