"""Data-only JSON encoding for a sign decision and its polynomial identities.

The caller supplies the expression. We reconstruct the coefficient ring from
that expression. No Python objects, code or expressions are read from JSON.
Replay may perform expensive exact arithmetic. Apply resource limits before
accepting untrusted files.
"""

from __future__ import annotations

import json
import re
from fractions import Fraction
from typing import TYPE_CHECKING

from flint import fmpz

from .ball import Ball, Dyadic
from .decision import Decision

if TYPE_CHECKING:
    from .real import Real

_FORMAT = "schanuel-sign-v1"


def _integer(n) -> str:
    # Decimal strings preserve integers across JSON implementations and
    # avoid Python's process-wide integer conversion limit.
    return fmpz(int(n)).str()


def _decode(s) -> int:
    if not isinstance(s, str) or not re.fullmatch(r"0|-?[1-9][0-9]*", s):
        raise ValueError("invalid certificate integer")
    return int(fmpz(s))


def _poly(p) -> list:
    return [
        [
            [_integer(k) for k in powers],
            _integer(c.x.numerator),
            _integer(c.x.denominator),
            _integer(c.y.numerator),
            _integer(c.y.denominator),
        ]
        for powers, c in sorted(p.items())
    ]


def _lift(w) -> dict:
    return {"multiplier": _poly(w.multiplier), "coefficients": [_poly(a) for a in w.coefficients]}


def dumps(d: Decision) -> str:
    record = {
        "format": _FORMAT,
        "sign": d.sign,
        "method": d.method,
        "bits": d.enclosure.bits,
        "bounds": [
            [_integer(t.mantissa), _integer(t.exponent)]
            for t in (d.enclosure.lower, d.enclosure.upper)
        ],
    }
    if d.proof:
        record["relations"] = [
            {"pair": r.pair, "vector": [_integer(n) for n in r.vector], "premise": _lift(r.premise)}
            for r in d.proof.relations
        ]
        record["conclusion"] = _lift(d.proof.conclusion)
    return json.dumps(record, sort_keys=True, separators=(",", ":"))


def _require(condition) -> None:
    if not condition:
        raise ValueError("invalid sign certificate")


def _array(value) -> list:
    _require(isinstance(value, list))
    return value


def _object(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _decode_proof(record, x):
    from sympy import QQ_I

    from .graph import ordered
    from .ideal import Membership
    from .tower import Relation, ZeroProof, compile_tower

    ring = compile_tower(ordered(x._node)).target.ring

    def polynomial(terms):
        data = {}
        for term in _array(terms):
            powers, a, b, c, d = _array(term)
            exponents = tuple(map(_decode, _array(powers)))
            _require(len(exponents) == ring.ngens and all(k >= 0 for k in exponents))
            _require(exponents not in data)
            re_num, re_den, im_num, im_den = map(_decode, (a, b, c, d))
            _require(re_den > 0 and im_den > 0 and (re_num or im_num))
            data[exponents] = QQ_I(Fraction(re_num, re_den), Fraction(im_num, im_den))
        return ring.from_dict(data)

    def lift(obj):
        _require(isinstance(obj, dict) and obj.keys() == {"multiplier", "coefficients"})
        return Membership(
            polynomial(obj["multiplier"]),
            tuple(polynomial(p) for p in _array(obj["coefficients"])),
        )

    relations = []
    for row in _array(record["relations"]):
        _require(isinstance(row, dict) and row.keys() == {"pair", "vector", "premise"})
        _require(type(row["pair"]) is int and row["pair"] >= 0)
        vector = tuple(map(_decode, _array(row["vector"])))
        relations.append(Relation(row["pair"], vector, lift(row["premise"])))
    return ZeroProof(tuple(relations), lift(record["conclusion"]))


def loads(expression: Real, text: str | bytes) -> Decision:
    """Decode and replay a certificate. Return only a verified decision."""
    from .real import Real

    x = Real(expression)
    record = json.loads(text, object_pairs_hook=_object)
    _require(isinstance(record, dict))
    keys = {"format", "sign", "method", "bits", "bounds"}
    method = record.get("method")
    _require(method in ("interval", "algebraic", "tower"))
    if method == "tower":
        keys.update(("relations", "conclusion"))
    _require(record.keys() == keys and record["format"] == _FORMAT)
    sign, bits = record["sign"], record["bits"]
    _require(type(sign) is int and sign in (-1, 0, 1))
    _require(type(bits) is int and bits >= 2)
    lo, hi = _array(record["bounds"])

    def point(row):
        mantissa, exponent = _array(row)
        return Dyadic(_decode(mantissa), _decode(exponent))

    enclosure = Ball(point(lo), point(hi), bits)
    proof = _decode_proof(record, x) if method == "tower" else None
    decision = Decision(sign, enclosure, proof, method == "algebraic")
    if not decision.verify(x):
        raise ValueError("certificate does not verify for this expression")
    return decision
