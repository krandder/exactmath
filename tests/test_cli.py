import json
import subprocess
import sys
from fractions import Fraction as Q

import pytest

from schanuel import DomainError, Real, i, parse, pi, sqrt
from schanuel.cli import main


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2^3^2", 512),
        ("2**3**2", 512),
        ("(-2)^2", 4),
        ("-2^2", -4),
        ("2^-3^2", Q(1, 512)),
        ("2/-2*4", -4),
        ("(+2) + -3 * 2", -4),
        (" 1e-100 + .5 + 02. ", Q(5, 2) + Q(1, 10**100)),
        ("1.25e+3/4", Q(625, 2)),
        ("root(27,1+2)", 3),
        ("alg(0,-2,0,1)", -sqrt(2)),
        ("alg(1,-2,0,1)", sqrt(2)),
        ("sin(pi/2) + cos(pi)", 0),
        ("log(e)", 1),
        ("exp(i*pi)", -1),
        ("im(log(complex(-2,0)))", pi),
        ("conj(complex(1,3))", 1 - 3 * i),
        ("re(sqrt(complex(-4,0)))", 0),
        ("i^4", 1),
        ("abs(3+4*i)", 5),
        ("arg(-1)", pi),
        ("atan(1) * 4", pi),
    ],
)
def test_parser(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "1.foo",
        "10 20",
        "2pi3",
        "pi()",
        "((2+3)",
        "2+",
        "2**",
        "2//3",
        "sin(,)",
        "sin(1,2)",
        "pow(2,3)",
        "root(3,1/2)",
        "alg(-1,-2,0,1)",
        "alg(2,-2,0,1)",
        "alg(0,1,0,1)",
        "foo",
        "pi.__class__",
        "__import__('os')",
        "1;exit()",
        "[x for x in y]",
        'open("file")',
        "nan",
        "0x10",
        "1e-",
        "i(2)",
        "pi=3",
        "2+3j",
    ],
)
def test_malformed_or_non_grammar(text):
    with pytest.raises(ValueError):
        parse(text)


@pytest.mark.parametrize("text", [".", "1e-", "1/-2", "-+1", "inf", "1.2.3", "1e3.0"])
def test_invalid_literal(text):
    with pytest.raises(ValueError):
        Real(text)


def test_arbitrary_length_decimal_input_without_global_side_effects():
    cap = sys.get_int_max_str_digits()
    text = "1234567890" * 1500
    assert str(Real(text)) == text
    assert parse("0." + text).to_fixed(len(text)) == "0." + text
    assert Real("-" + text + "/2") == -Real(text) / 2
    assert sys.get_int_max_str_digits() == cap


def test_cli_proof_and_machine_output(capsys):
    assert main(["cos(pi/5)", "--compare", "(1+sqrt(5))/4", "--proof", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["result"] == "="
    assert data["proof"]["verified"] and data["proof"]["relations"] == [[-1, 5]]
    assert "v" in data["proof"]["multiplier"]
    assert main(["exp(pi*sqrt(163))", "--compare", "262537412640768744", "--proof"]) == 0
    assert capsys.readouterr().out.startswith("<\nVerified interval")
    assert main(["pi", "--sign", "--proof"]) == 0
    assert capsys.readouterr().out.startswith("1\nVerified interval")
    assert main(["--demo", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 7 and rows[-1]["result"] == ">"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["pi", "--fixed", "10"], "3.1415926536"),
        (["pi", "--fixed", "5", "--radix", "16"], "3.243f7"),
        (["2^-150", "--f32", "--mode", "toward-positive"], "0x00000001 1e-45"),
        (["--f64", "--", "-2^-1075"], "0x8000000000000000 -0"),
        (["pi", "--f64"], "0x400921fb54442d18 3.141592653589793"),
        (["exp(-10^10)", "--digits", "6"], "9.27858e-4342944820"),
        (["1/3", "--symbolic"], "1/3"),
        (["1", "--ball", "20"], "[1*2^0, 1*2^0]"),
    ],
)
def test_cli_output(capsys, args, expected):
    assert main(args) == 0
    assert capsys.readouterr().out.strip() == expected


@pytest.mark.parametrize(
    "expr", ["log(-1)", "sqrt(-1)", "tan(pi/2)", "1/(log(2)+log(3)-log(6))", "i", "2+"]
)
def test_cli_rejects_undefined_values(expr, capsys):
    assert main([expr]) == 2
    io = capsys.readouterr()
    assert io.out == "" and io.err.startswith("schanuel:") and "Traceback" not in io.err


def test_module_entrypoint():
    proc = subprocess.run(
        [sys.executable, "-m", "schanuel", "pi", "--f32"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "0x40490fdb 3.1415927"
    assert proc.stderr == ""


def test_real_branch_is_explicit():
    with pytest.raises(DomainError):
        parse("log(-2)")
    assert parse("log(complex(-2,0))").imag == pi
