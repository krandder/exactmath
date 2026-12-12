"""Adaptive sign decisions and a separate replay path."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from .ball import Ball, Indeterminate, workprec
from .graph import Node, NonAlgebraicGraph, evaluate, evaluate_algebraic, evaluated, ordered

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
    algebraic_zero: bool = False

    @property
    def method(self) -> str:
        if self.algebraic_zero:
            return "algebraic"
        return "tower" if self.proof is not None else "interval"

    def to_json(self) -> str:
        """Save the complete sign evidence as data, without the expression."""
        from .certificate import dumps

        return dumps(self)

    @classmethod
    def from_json(cls, expression: Real, text: str | bytes) -> Decision:
        """Load and verify saved evidence against the supplied expression.

        Invalid evidence raises ValueError. Replay can be expensive. Apply
        external resource limits when checking untrusted inputs.
        """
        from .certificate import loads

        return loads(expression, text)

    def verify(self, expression: Real) -> bool:
        from .real import Real

        root = Real(expression)._node
        nodes = ordered(root)
        bits = self.enclosure.bits
        with workprec(bits):
            try:
                values = evaluate(nodes, bits)
            except Indeterminate:
                return False
            if self.enclosure != Ball._from_arb(values[root], bits):
                return False
            if self.algebraic_zero:
                try:
                    return self.sign == 0 and self.proof is None and evaluate_algebraic(root) == 0
                except NonAlgebraicGraph:
                    return False
            if self.proof is None:
                return self.enclosure.sign == self.sign and self.sign in (-1, 0, 1)
            from .tower import ZeroProof, verify_zero

            return (
                self.sign == 0
                and self.enclosure.sign in (None, 0)
                and isinstance(self.proof, ZeroProof)
                and verify_zero(nodes, values, self.proof)
            )


def try_sign(root: Node, max_bits: int) -> int | None:
    """Try only numerical separation, capping the precision passed to evaluate."""
    if not isinstance(max_bits, int) or max_bits < 2:
        raise ValueError("max_bits must be an integer of at least 2")
    if root.op == "q":
        return (root.data > 0) - (root.data < 0)
    nodes = ordered(root)
    bits = min(96, max_bits)
    while True:
        try:
            result = Ball._from_arb(evaluate(nodes, bits)[root], bits).sign
            if result is not None:
                return result
        except Indeterminate:
            pass
        if bits == max_bits:
            return None
        bits = min(bits * 2, max_bits)


def decide(root: Node, *, use_lll: bool = True) -> Decision:
    nodes = ordered(root)
    bits, search = 96, None
    algebraic_nonzero = False
    while True:
        bits, values = evaluated(nodes, bits)
        ball = Ball._from_arb(values[root], bits)
        if ball.sign is not None:
            return Decision(ball.sign, ball)
        if algebraic_nonzero:
            bits *= 2
            continue
        # Refine cheaply once before constructing a polynomial field.
        if bits >= 192:
            # Very close inequalities can be much cheaper to separate than
            # even one full ideal quotient. Try a few higher precisions
            # before the first elimination. Still build small zero proofs
            # at the original precision. Never use overlap as evidence.
            if search is None:
                # Re-isolating a large polynomial at thousands of bits is
                # not always cheap. Reserve deeper probes for large inputs.
                large = any(
                    n.op == "q"
                    and max(n.data.numerator.bit_length(), n.data.denominator.bit_length()) > 512
                    or n.op == "pow"
                    and n.data > 512
                    for n in nodes
                )
                for extra in (768, 3072, 12288) if large else (768,):
                    if extra <= bits:
                        continue
                    try:
                        early = Ball._from_arb(evaluate(nodes, extra)[root], extra)
                    except Indeterminate:
                        continue
                    if early.sign is not None:
                        return Decision(early.sign, early)
            # Multiple radicals combined with roots of unity can leave a
            # large product of conjugate sets in the local ideal. First
            # collapse each algebraic intermediate to its selected root.
            if (
                search is None
                and any(n.op in ("sin", "cos") for n in nodes)
                and sum(n.op in ("root", "alg") for n in nodes) >= 2
                and all(n.op not in ("exp", "log", "atan") for n in nodes)
            ):
                try:
                    if evaluate_algebraic(root, limit=256) == 0:
                        return Decision(0, ball, algebraic_zero=True)
                    algebraic_nonzero = True
                    bits *= 2
                    continue
                except NonAlgebraicGraph:
                    pass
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
