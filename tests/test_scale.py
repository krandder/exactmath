"""Extreme exponents must not allocate the intervening decimal places."""

from decimal import Decimal
from fractions import Fraction

import pytest

from schanuel import Real, Rounding, calc, parse
from schanuel.graph import ordered
from schanuel.web_worker import calculate


@pytest.mark.parametrize("power", [10**10, -(10**10), 2**70, -(2**70)])
@pytest.mark.parametrize("coefficient", ["1", "-1", "1.25", "-2.5", "9.99"])
def test_compact_scientific_literals(power, coefficient):
    literal = f"{coefficient}e{power:+d}"
    value = Real(literal)
    assert value == parse(literal)
    assert len(ordered(value._node)) <= 7
    assert calc(literal) == literal
    assert calculate(literal) == {"result": literal, "exact": True}
    direction = -1 if coefficient.startswith("-") else 1
    assert value.sign() == direction
    assert value.to_f64_bits() == ((direction < 0) << 63) | ((power > 0) * 0x7FF0000000000000)
    assert value.to_f32_bits() == ((direction < 0) << 31) | ((power > 0) * 0x7F800000)
    if abs(power) == 10**10:
        assert Real(Decimal(literal)) == value
    if power < 0:
        assert value.to_fixed(2) == ("-0.00" if direction < 0 else "0.00")
    else:
        with pytest.raises(ValueError, match="Too large"):
            calculate(literal, 2)


def test_ties_carry_and_cross_cancellation():
    k = 10**10
    a = Real(f"2.5e{k}")
    assert a.to_scientific(1) == f"2e+{k}"
    assert a.to_scientific(1, mode=Rounding.NEAREST_AWAY) == f"3e+{k}"
    assert (-a).to_scientific(1, mode=Rounding.TOWARD_NEGATIVE) == f"-3e+{k}"
    assert Real(f"9.999e{k}").to_scientific(3) == f"1.00e+{k + 1}"
    assert a == Real(f"250e{k - 2}")
    assert a * 2 * Real(f"2e-{k}") == 10
    assert 1 / a == Real(f"4e-{k + 1}")
    assert a / Real(f"4e{k}") == Fraction(5, 8)
    assert 10 * a - Real(f"2.5e{k + 1}") == 0
    assert (a + Real(f"1.5e{k}")).to_scientific(3) == f"4.00e+{k}"
    assert (3 * a / 5).to_scientific(2) == f"1.5e+{k}"
    assert (-a * a).to_scientific(3) == f"-6.25e+{2 * k}"
    assert Real(10) ** (-k) == Real(f"1e-{k}")
    assert Real("-0.e10000000000").to_f64_bits() == 1 << 63


def test_very_long_exponent_field_with_leading_zeros():
    assert Real("12e+" + "0" * 5500 + "2") == 1200
    assert calc("1e-" + "0" * 5500 + "6") == "0.000001"
