"""Check an entire receipt at build time, then reuse it for a batch of orders."""

from pathlib import Path
from tempfile import TemporaryDirectory

import exactmath as em


def build():
    """The function body runs once. All output fields share one calculation."""

    @em.function(
        price=em.Input(0, 100_000, places=2),
        quantity=em.Input(1, 100),
        tax=em.Input(0, 1, places=4),
        places=2,
        max_steps=13,
        max_bits=50,
        max_cases=0,
    )
    def receipt(price, quantity, tax):
        subtotal = price * quantity
        charge = round(subtotal * tax, 2)
        return {
            "subtotal": subtotal,
            "tax": charge,
            "total": subtotal + charge,
            "free_shipping": subtotal >= 50,
        }

    return receipt


def startup(path):
    """Verify once, with a deployment budget for 100 rows."""
    plan = em.Plan.from_json(path.read_bytes())
    return plan.for_batch(100, max_steps=1300, max_bits=50, max_cases=0)


def main():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "orders.json"
        receipt = build()
        path.write_text(receipt.to_json(), encoding="utf-8")
        print(receipt.explain(details=True))
        batch = startup(path)

    # The loaded plan needs neither the file nor any symbolic computation.
    rows = [
        {"price": "19.99", "quantity": 3, "tax": "0.075"},
        {"price": "1.00", "quantity": 1, "tax": "0.005"},
        {"price": "3.00", "quantity": 1, "tax": "0.005"},
    ]
    bills = batch(rows)
    assert bills[0] == {"subtotal": "59.97", "tax": "4.50", "total": "64.47", "free_shipping": True}
    # Half a cent rounds down to even zero. One and a half cents rounds up to two.
    assert [bill["tax"] for bill in bills] == ["4.50", "0.00", "0.02"]
    for bill in bills:
        print(bill)
    try:
        batch([rows[0], {**rows[1], "quantity": 0}])
    except em.InputError as error:
        assert error.row == 2
        print(error)
    else:
        raise AssertionError("A zero quantity must invalidate this batch.")


if __name__ == "__main__":
    main()
