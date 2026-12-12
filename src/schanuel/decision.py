"""Adaptive sign decisions and a separate replay path."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from .ball import Ball, workprec
from .graph import Node, evaluate, evaluated, ordered

if TYPE_CHECKING:
    from .real import Real
    from .tower import ZeroProof


@dataclass(frozen=True, slots=True)
class Decision:
    """Certified sign and the enclosure used, optionally with a local identity.

    verify recomputes the enclosures from a supplied expression and checks
    all relations and polynomial identities without running proof search.
    """

    sign: int
    enclosure: Ball
    proof: ZeroProof | None = None

    @property
    def method(self) -> str:
        return "tower" if self.proof is not None else "interval"

    def verify(self, expression: Real) -> bool:
        from .real import Real
        from .tower import ZeroProof, verify_zero

        root = Real(expression)._node
        nodes = ordered(root)
        bits = self.enclosure.bits
        with workprec(bits):
            values = evaluate(nodes, bits)
            if self.enclosure != Ball._from_arb(values[root], bits):
                return False
            if self.proof is None:
                return self.enclosure.sign == self.sign and self.sign in (-1, 0, 1)
            return (
                self.sign == 0
                and self.enclosure.sign in (None, 0)
                and isinstance(self.proof, ZeroProof)
                and verify_zero(nodes, values, self.proof)
            )


def decide(root: Node, *, use_lll: bool = True) -> Decision:
    nodes = ordered(root)
    bits, search = 96, None
    while True:
        bits, values = evaluated(nodes, bits)
        ball = Ball._from_arb(values[root], bits)
        if ball.sign is not None:
            return Decision(ball.sign, ball)
        # Refine cheaply once before constructing a polynomial field.
        if bits >= 192:
            from .tower import Search, verify_zero

            if search is None:
                search = Search(nodes, use_lll=use_lll)
            with workprec(bits):
                proof = search.attempt(values, bits)
                if proof is not None:
                    if not verify_zero(nodes, values, proof):
                        raise ArithmeticError("tower certificate did not replay")
                    return Decision(0, ball, proof)
        # A long integer-relation search should not require exponentially
        # many bits per enumeration step. Grow quadratically after 6144.
        if bits < 6144:
            bits *= 2
        else:
            from math import isqrt

            bits += 32 * isqrt(bits)


@lru_cache(maxsize=2048)
def sign(root: Node) -> int:
    if root.op == "q":
        return (root.data > 0) - (root.data < 0)
    return decide(root).sign
