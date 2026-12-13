"""Small end-to-end checks. Run with python examples/recipes.py after installation."""

from decimal import Decimal
from fractions import Fraction

from exactmath import Decision, Ordering, Real, Rounding, calc, log, parse, pi, real_roots, sqrt


def everyday():
    total = calc("price * (1 + tax)", price="19.99", tax=Decimal("0.075"), places=2)
    assert total == "21.49"
    savings = calc(
        "principal * (1 + rate / 12)^(12 * years)",
        principal=1000,
        rate="0.05",
        years=5,
        places=2,
    )
    assert savings == "1283.36"
    print(f"Total after tax    {total}")
    print(f"After five years   {savings}")


def geometry():
    # Sign of the oriented area for points (0,0), (1,√2), (√2,2+delta).
    # Round the individual coordinates to binary64 and the tiny displacement
    # disappears. An exact predicate also recognizes the collinear case.
    diagonal = sqrt(2)
    for sign in (-1, 0, 1):
        delta = Fraction(sign, 1 << 500)
        area = (2 + delta) - diagonal * diagonal
        order = area.try_cmp(0, max_bits=128)
        if order is None:
            order = area.cmp(0)
        assert order == Ordering(sign)
    print("Orientation        clockwise, collinear, counterclockwise")


def numerical_reference():
    # A tiny excess above a binary32 midpoint. Rounding to binary64 first
    # would lose the excess, giving the even lower neighbor on a second round.
    x = parse("1 + 2^-24 + 2^-100")
    assert x.to_f32_bits() == 0x3F800001
    assert Real.from_float(float(x)).to_f32_bits() == 0x3F800000
    assert x.to_f32_bits(Rounding.TOWARD_ZERO) == 0x3F800000
    print(f"Direct binary32    0x{x.to_f32_bits():08x}")


def algebra_and_proofs():
    ((r, multiplicity),) = real_roots([-pi, -1, 0, 0, 0, 1])
    assert multiplicity == 1 and r**5 == r + pi
    print(f"Quintic root       {r:.24f}")
    difference = log(2) + log(3) - log(6)
    proof = difference.decide().to_json()
    assert Decision.from_json(difference, proof).sign == 0
    print("Logarithm identity verified")


if __name__ == "__main__":
    everyday()
    geometry()
    numerical_reference()
    algebra_and_proofs()
