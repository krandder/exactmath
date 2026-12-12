from decimal import Decimal, localcontext
from fractions import Fraction

import pytest

from schanuel import Ball, Complex, Ordering, Real, exp, log, pi, sqrt


@pytest.mark.parametrize("v", ["0.10", "1e-98", "-0.0000", "-42", "3.1415926535897932384626433832"])
def test_decimal_exact_input(v):
    with localcontext() as ctx:
        ctx.prec = 2
        d = Decimal(v)
        x = Real(d)
        assert x == d and x.rational == Fraction(d)
        assert x + d == 2 * Real(v)
        assert Complex(x) == d
        assert Ball.point(d).contains(Fraction(d))
        assert x.to_f64_bits() == Real(v).to_f64_bits()


def test_literal_guidance():
    with pytest.raises(TypeError, match="from_float"):
        Real(0.1)
    for s in ["NaN", "-Infinity", "sNaN"]:
        with pytest.raises(ValueError, match="finite"):
            Real(Decimal(s))


def test_round_preserves_exact_decimals():
    assert round(Real("2.675"), 2) == Fraction(268, 100)
    assert round(Real("2.685"), 2) == Fraction(268, 100)
    assert round(pi, 5) == Real("3.14159")
    assert round(-pi) == -3
    assert round(Real(250), -2) == 200
    assert type(round(pi)) is int
    assert isinstance(round(pi, 0), Real)
    assert round(Real("-0.001"), 2).to_f64_bits() == 1 << 63
    assert round(log(2) + log(3) - log(6) + 9 * Real("0.05"), 1) == Real("0.4")
    with pytest.raises(TypeError):
        round(pi, 3.5)


@pytest.mark.parametrize(
    ("x", "spec", "expected"),
    [
        (pi, "", "pi"),
        (pi, ".2f", "3.14"),
        (pi, ".0e", "3e+00"),
        (-pi, "E", "-3.141593E+00"),
        (sqrt(2), "+.12f", "+1.414213562373"),
        (Real("12345.125"), ",.2f", "12,345.12"),
        (Real("-123456789.555"), "_.2f", "-123_456_789.56"),
        (Real("0.315"), " .1%", " 31.5%"),
        (Real("-0"), ".0%", "-0%"),
        (Real("1e-2000"), "+.1E", "+1.0E-2000"),
        (exp(log(2)), ".3f", "2.000"),
        (Real("1.005"), ".2f", "1.00"),
    ],
)
def test_exact_f_strings(x, spec, expected):
    assert f"{x:{spec}}" == expected


def test_unsupported_format_never_coerces_to_float():
    with pytest.raises(ValueError, match="unsupported"):
        format(pi, "g")


def test_interval_budget_does_not_guess_or_start_search(monkeypatch):
    from schanuel import decision, tower

    z = log(2) + log(3) - log(6)
    tiny = z + Fraction(1, 1 << 1000)
    # Construction checks the pole before starting a bounded attempt.
    inv = 1 / tiny
    requests = []
    evaluate = decision.evaluate

    def record(nodes, bits):
        requests.append(bits)
        return evaluate(nodes, bits)

    def forbidden(*args, **kwargs):
        raise AssertionError("entered an unbounded code path")

    monkeypatch.setattr(decision, "evaluate", record)
    monkeypatch.setattr(decision, "evaluated", forbidden)
    monkeypatch.setattr(tower, "Search", forbidden)
    assert pi.try_cmp(3) is Ordering.Greater
    assert pi.try_cmp(4) is Ordering.Less
    assert pi.try_cmp(pi) is Ordering.Equal
    assert z.try_sign() is None
    assert tiny.try_cmp(0) is None
    assert inv.try_sign(max_bits=137) is None
    assert requests[-2:] == [96, 137]
    assert max(requests) <= 256
    assert tiny.try_sign(max_bits=1200) == 1
    assert requests[-1] == 1200
    assert inv.try_sign(max_bits=2000) == 1
    with pytest.raises(ValueError):
        Real(0).try_sign(max_bits=1)
