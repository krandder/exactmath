"""Run with python examples/compiled.py after installing ExactMath."""

from fractions import Fraction

import exactmath as em


@em.function(
    price=em.Input(0, 100_000, places=2),
    tax=em.Input(0, 1, places=4),
    places=2,
    max_bits=64,
    max_steps=8,
)
def checkout(price, tax):
    return price * (1 + tax)


@em.function(
    bill=em.Input(0, 10_000, places=2),
    people=em.Input(0, 20),
    require=lambda people: people > 0,
    places=2,
)
def split(bill, people):
    return bill / people


def main():
    assert checkout.grid_size == 100_010_010_001
    assert checkout("19.99", "0.075") == "21.49"
    print("Price with tax", checkout(price="19.99", tax="0.075"))
    print(checkout.explain())

    # These are the same steps an application can use at startup.
    saved = checkout.to_json()
    verified = em.Plan.from_json(saved)
    verified.check_budget(max_bits=64, max_steps=8, max_cases=0)
    assert verified(12, "0.0825") == "12.99"

    assert split(10, 3) == "3.33"
    try:
        split(10, 0)
    except em.InputError as exc:
        print("Rejected before dividing.", exc)
    else:
        raise AssertionError("zero people should be rejected")

    # The contract states when a price is rounded.
    line = em.Input(0, 10_000, places=3)
    per_line = em.compile("round(a,2) + round(b,2)", a=line, b=line, places=2)
    at_end = em.compile("a + b", a=line, b=line, places=2)
    assert per_line("1.005", "1.005") == "2.00"
    assert at_end("1.005", "1.005") == "2.01"
    print("Rounded by line or at the end", per_line("1.005", "1.005"), at_end("1.005", "1.005"))

    # A closed real coefficient is eliminated for this particular output.
    area = em.compile("pi * radius²", radius=em.Input(0, 10**10, places=2), places=2, max_steps=5)
    assert area.grid_size == 1_000_000_000_001
    assert area(7) == "153.94"
    print("Circle area", area(7))
    print(area.explain())

    # Compare distance with a threshold exactly, including the boundary.
    coordinate = em.Input(-(10**6), 10**6, places=3)
    within = em.compile(
        "hypot(x,y) <= radius", x=coordinate, y=coordinate, radius=em.Input(0, 10**6, places=3)
    )
    assert within(3, 4, 5) and not within(3, 4, "4.999")
    diagonal = em.compile("hypot(x,y)", x=coordinate, y=coordinate, binary="f32")
    assert diagonal(3, 4) == 0x40A00000
    print("Distance at most 5", within(3, 4, 5))

    # A hidden identity is certified once. Every call returns an exact fraction.
    offset = em.compile(
        "x + (atan(1/2) + atan(1/3) - pi/4)",
        x=em.Input(-(10**6), 10**6, places=2),
    )
    assert offset.bounds.proofs >= 1
    checked = em.Plan.from_json(offset.to_json())
    assert checked("1.25") == Fraction(5, 4)
    print("Identity checked at build time", checked("1.25"))
    print(checked.explain())

    try:
        checkout.check_budget(max_steps=5)
    except em.CompileError as exc:
        print("Rejected by the deployment budget.", exc)
    else:
        raise AssertionError("a five-step budget should fail")


if __name__ == "__main__":
    main()
