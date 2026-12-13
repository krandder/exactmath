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


def test_grouped_batch_check_and_run(tmp_path, capsys, monkeypatch):
    assert (
        main(
            [
                "compile",
                "--output",
                "share=bill/people",
                "--output",
                "low=bill/people<=5",
                "--input",
                "bill",
                "0",
                "100",
                "2",
                "--input",
                "people",
                "0",
                "10",
                "0",
                "--require",
                "people>0",
                "--places",
                "2",
            ]
        )
        == 0
    )
    path = tmp_path / "group.json"
    path.write_text(capsys.readouterr().out)
    assert main(["check", str(path), "--details", "--max-rows", "20", "--max-steps", "200"]) == 0
    report = capsys.readouterr().out
    assert "guard people>0" in report and "200 plan steps for 20 rows" in report
    assert "share in 2 decimal places" in report and "low in boolean" in report
    assert main(["check", str(path), "--max-rows", "20", "--max-steps", "199"]) == 2
    assert "max_steps=199" in capsys.readouterr().err
    assert main(["run", str(path), "bill=10", "people=3"]) == 0
    assert json.loads(capsys.readouterr().out) == {"share": "3.33", "low": True}
    rows = tmp_path / "rows.json"
    rows.write_text('[[10,3],{"bill":20.01,"people":2}]')
    assert main(["run", str(path), "--batch", str(rows), "--timeout", "30"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"share": "3.33", "low": True},
        {"share": "10.00", "low": False},
    ]
    for text, flags, error in [
        ("[[10,3],[1,0]]", [], "Row 2"),
        ("[[10,3],[1,1]]", ["--max-rows", "1"], "At most 1"),
        ("[[10,3],[1,1]]", ["--max-steps", "19"], "max_steps=19"),
        ("[[1,1]]", ["bill=1"], "either"),
        ('{"bill":10}', [], "array"),
        ('[{"bill":2,"bill":4,"people":3}]', [], ""),
    ]:
        monkeypatch.setattr(sys, "stdin", io.StringIO(text))
        assert main(["run", str(path), "--batch", "-", *flags]) == 2
        result = capsys.readouterr()
        assert not result.out and error in result.err
    assert main(["run", str(path), "--max-rows", "3"]) == 2
    assert "--batch" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["compile"],
        ["compile", "x", "--output", "x=1"],
        ["compile", "--output", "a=1", "--output", "a=2"],
        ["compile", "--output", "a"],
        ["run", "-", "--batch", "-"],
    ],
)
def test_bad_group_options(capsys, args):
    assert main(args) == 2
    result = capsys.readouterr()
    assert not result.out and result.err


@pytest.mark.parametrize(
    "options,expected",
    [
        ([], ["1/3", "2/3"]),
        (["--binary", "f32"], ["0x3eaaaaab", "0x3f2aaaab"]),
        (["--places", "2"], ["0.33", "0.67"]),
    ],
)
def test_batch_format_keeps_exact_values_as_text(options, expected, tmp_path, monkeypatch, capsys):
    assert main(["compile", "x/3", "--input", "x", "0", "3", "0", *options]) == 0
    path = tmp_path / "p.json"
    path.write_text(capsys.readouterr().out)
    monkeypatch.setattr(sys, "stdin", io.StringIO("[1,2]"))
    assert main(["run", str(path), "--batch", "-"]) == 0
    assert json.loads(capsys.readouterr().out) == expected
