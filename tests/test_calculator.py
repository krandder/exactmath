import doctest
import io
import json
import sys
from fractions import Fraction

import pytest

from schanuel import Real, calc, calculator, parse, pi
from schanuel.cli import main


@pytest.mark.parametrize(
    ("expression", "answer"),
    [
        ("0.1 + 0.2", "0.3"),
        ("1.2 × 3 − 0.6", "3"),
        ("19.99 * (1 + 7.5%)", "21.48925"),
        ("15% of 80", "12"),
        ("2(3 + 4)", "14"),
        ("(1+2)(3+4)", "21"),
        ("√(3² + 4²)", "5"),
        ("2√9", "6"),
        ("10⁻³", "0.001"),
        ("2¹⁰", "1024"),
        ("12 ÷ (2 × 3)", "2"),
        ("2pi = 2π", True),
        ("SIN(30°)", "0.5"),
        ("sin(90°)", "1"),
        ("ln(e)", "1"),
        ("-2²", "-4"),
        ("2.1e-9", "2.1e-9"),
        ("-.001", "-0.001"),
        ("-0.0", "-0"),
        ("0.1 + 0.2 = 0.3", True),
        ("0.1 + 0.2 == 0.3000000000000000000001", False),
        ("cos(60°) ≠ 1/2", False),
        ("1/3 < 0.34", True),
        ("π ≥ 3.14", True),
        ("pi <= 3", False),
        ("2 ≥ 2", True),
        ("π > 22/7", False),
        ("1/3 != 0.33333333333333333333", True),
        ("√2 × √8", "4"),
        ("exp(iπ) = -1", True),
        ("2^-400 > 0", True),
        ("exp(-10^10)", "9.2785844203248725781e-4342944820"),
        ("1/3", "0.33333333333333333333"),
        ("sqrt(2)", "1.4142135623730950488"),
        ("pi", "3.1415926535897932385"),
        ("123456789012345678901234567890", "123456789012345678901234567890"),
    ],
)
def test_calculator(expression, answer):
    result = calc(expression)
    assert type(result) is type(answer) and result == answer


def test_calculator_doctests():
    failed, count = doctest.testmod(calculator)
    assert not failed and count >= 4


def test_keep_exact_values_for_reuse():
    assert calc("1/3", places=2) == "0.33"
    assert parse("1/3") * 3 == 1
    assert parse("2π") == pi * 2
    assert calc("1.005", places=2) == "1.00"
    assert calc("1.015", places=2) == "1.02"
    assert calc("log(2) + log(3) - log(6)") == "0"
    assert calc("1e-400") != "0"
    assert Real(calc("2^-400")) > 0
    assert parse("2^3^2") == 512
    assert parse("2^-2") == Fraction(1, 4)


@pytest.mark.parametrize(
    "text",
    [
        "1 < 2 < 3",
        "3 = = 3",
        "2.3.4",
        "3 5",
        "1<>2",
        "pi()",
        "10% of",
        "4xx",
        "a = 6",
        "log()",
        "2 + )",
        "√",
        "ans",
        "1 >",
    ],
)
def test_bad_calculator_input(text):
    with pytest.raises(ValueError):
        calc(text)


@pytest.mark.parametrize(
    ("text", "msg"),
    [
        ("1/0", "divide by zero"),
        ("sqrtt(2)", "Did you mean sqrt"),
        ("log(-1)", "greater than zero"),
        ("sqrt(-1)", "negative number"),
        ("(2+3", "closing parenthesis"),
        ("tan(90°)", "undefined"),
    ],
)
def test_explanations(text, msg, capsys):
    assert main([text]) == 2
    output = capsys.readouterr()
    assert msg in output.err
    assert not output.out


def test_session_preserves_exact_answer_after_errors_and_comparisons(monkeypatch, capsys):
    lines = "places 2\n1/3\n1/0\nans > .33\nans * 3\nauto\nans + 1\nquit\n8\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))
    assert main([]) == 2
    output = capsys.readouterr()
    assert output.out.splitlines() == ["0.33", "Yes", "1.00", "2"]
    assert "divide by zero" in output.err


def test_session_pipe_json(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("1/3\n3ans = 1\nbad\n"))
    assert main(["--json", "--places", "2"]) == 2
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows[0]["result"] == "0.33" and rows[1]["result"] is True
    assert "error" in rows[2]


def test_cli_default_display_inline_proof_and_negative_input(capsys):
    assert main(["0.1 + 0.2"]) == 0
    assert capsys.readouterr().out == "0.3\n"
    assert main(["-pi/2", "--places", "3"]) == 0
    assert capsys.readouterr().out == "-1.571\n"
    assert main(["-pi", "--compare", "-e"]) == 0
    assert capsys.readouterr().out == "<\n"
    assert main(["sqrt(2)^2 = 2", "--proof", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["result"] is True and data["proof"]["verified"]
    assert main(["sin(30°) = 1", "--sign"]) == 2
    assert main(["pi", "--proof"]) == 2
    assert main(["1/3 > 0.3333333333333333333334"]) == 0
    assert capsys.readouterr().out == "No\n"


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("hypot(3,4)", "5"),
        ("hypot(1,2,2)", "3"),
        ("max(1, 2.1, 2.01, -10)", "2.1"),
        ("min(pi, 22/7) = pi", True),
        ("floor(-pi)", "-4"),
        ("ceil(-pi)", "-3"),
        ("round(2.5)", "2"),
        ("round(3.5)", "4"),
        ("round(2.675, 2)", "2.68"),
        ("round(125, -1)", "120"),
        ("log(8, 2)", "3"),
        ("log(1/4, 1/2)", "2"),
        ("log(1000, 10) = 3", True),
        ("exp(π√163) < 262537412640768744", True),
    ],
)
def test_common_functions(formula, expected):
    assert calc(formula) == expected


def test_named_values_are_exact_and_cannot_inject_code():
    from decimal import Decimal

    from schanuel import Complex, log, sqrt

    assert calc("price × (1 + tax)", price="19.99", tax=Decimal("0.075"), places=2) == "21.49"
    assert calc("amount / people", amount="19.99", people=3, places=2) == "6.66"
    assert calc("π radius²", radius=2, places=3) == "12.566"
    assert calc("width² + height² = diagonal²", width=3, height=4, diagonal=5)
    assert calc("2radius = diameter", Radius=sqrt(2), diameter=sqrt(8))
    assert parse("a + b", a=Fraction(1, 3), b=Fraction(2, 3)) == 1
    assert parse("z²", z=Complex(0, 1)) == -1
    assert log(81, 3) == 4
    for values in [{"pi": 2}, {"sqrt": 9}, {"x": 1, "X": 2}, {"2x": 1}, {"ans": 1}, {"x": "1+2"}]:
        with pytest.raises(ValueError):
            calc("x + 1", **values)
    with pytest.raises(TypeError, match="from_float"):
        calc("x", x=0.1)
    with pytest.raises(ValueError, match="base"):
        calc("log(2,1)")
    with pytest.raises(ValueError, match="base"):
        calc("log(3,-2)")
    with pytest.raises(ValueError):
        calc("min()")
