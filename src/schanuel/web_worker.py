"""One isolated calculator request. Never reuse this process for another user."""

from __future__ import annotations

import json
import sys

from flint import fmpz

from .calculator import automatic, explain_error
from .parser import Comparison, query
from .real import Real


def calculate(expression: str, places: int | None = None) -> dict:
    """Compare with the decimal actually shown before labeling it exact."""
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("Type a calculation first.")
    if places is not None and (type(places) is not int or not 0 <= places <= 10_000):
        raise ValueError("Choose between 0 and 10,000 decimal places, or leave it on Auto.")
    item = query(expression)
    if isinstance(item, Comparison):
        difference = item.left - item.right
        decision = difference.decide()
        if not decision.verify(difference):
            raise ArithmeticError("The comparison could not be verified.")
        return {
            "result": item.truth(decision.sign),
            "order": ("less than", "equal to", "greater than")[decision.sign + 1],
            "exact": True,
        }
    if places is not None:
        # Avoid a giant fixed-size display. Scientific mode keeps the
        # exponent compact, even for a number with billions of digits.
        ball = item.enclose(64)
        if any(t.mantissa and t.order() >= 100_000 for t in (ball.lower, ball.upper)):
            raise ValueError(
                "Too large for fixed decimal places. Choose Auto to use powers of ten."
            )
        text = item.to_fixed(places)
    else:
        text = automatic(item)
    body, _, power = text.partition("e")
    shown = Real(body)
    if power:
        shown *= Real(10) ** int(fmpz(power.removeprefix("+")))
    result = {"result": text, "exact": item == shown}
    if (
        (q := item.rational) is not None
        and not result["exact"]
        and max(q.numerator.bit_length(), q.denominator.bit_length()) <= 140
    ):
        result["fraction"] = str(q)
    return result


def main() -> None:
    # Keep accidental huge expressions inside a disposable worker. The
    # mathematical API itself has no calculator limits.
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        cap = 768 * 1024**2
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        limit = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict) or request.keys() - {"expression", "places"}:
            raise ValueError("Enter a calculation and an optional number of decimal places.")
        record = calculate(request.get("expression"), request.get("places"))
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        record = {"error": explain_error(exc)}
    except MemoryError:
        record = {"error": "This calculation needs more memory. Try a shorter expression."}
    print(json.dumps(record))


if __name__ == "__main__":
    main()
