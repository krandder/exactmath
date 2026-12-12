"""Richardson-style local zero certificates for elementary constant towers.

Every variable is an actual selected value. The search is speculative. The
checker only uses identities over Q(i), validated domains, and interval
exclusions. Schanuel is used in the termination proof in DESIGN.md.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, count, islice, product
from math import gcd, lcm

from flint import acb, arb, fmpq, fmpz_mat
from sympy import QQ_I
from sympy.polys.fields import FracElement, field
from sympy.polys.rings import PolyElement

from .graph import Node
from .ideal import Membership, quotient_witnesses

Vector = tuple[int, ...]
_TRIG = {"cos", "sin"}
_PAIR = _TRIG | {"pi", "exp", "log", "atan"}
_VARIABLE = _PAIR | {"root", "alg", "polyroot"}


@dataclass(frozen=True, slots=True)
class Relation:
    """A proved rational dependence on predecessor exponents."""

    pair: int
    vector: Vector
    premise: Membership


@dataclass(frozen=True, slots=True)
class ZeroProof:
    """The full set of extra equations used and the final membership lift."""

    relations: tuple[Relation, ...]
    conclusion: Membership


@dataclass(frozen=True, slots=True)
class _Pair:
    z: FracElement
    w: FracElement
    logarithm: bool  # w is already in the preceding field


@dataclass(frozen=True, slots=True)
class _Step:
    source: Node
    equation: PolyElement | None
    pair: _Pair | None


@dataclass(frozen=True, slots=True)
class _Tower:
    steps: tuple[_Step, ...]
    target: PolyElement

    @property
    def pairs(self) -> tuple[_Pair, ...]:
        return tuple(s.pair for s in self.steps if s.pair is not None)


def _key(n: Node) -> Node | tuple[str, Node]:
    # Reuse exp(i*x) across both functions of exactly the same DAG node.
    return ("circle", n.args[0]) if n.op in _TRIG else n


def compile_tower(nodes: tuple[Node, ...]) -> _Tower:
    """Topological translation into a sparse rational function field."""
    size = len({_key(n) for n in nodes if n.op in _VARIABLE})
    # Newest generator first in lexicographic order for triangular reduction.
    names = ",".join(f"v{j}" for j in reversed(range(max(1, size))))
    k, *gens = field(names, QQ_I)
    imaginary = k(QQ_I(0, 1))
    variables, expressions, steps = {}, {}, []
    for n in nodes:
        args = [expressions[a] for a in n.args]
        if n.op == "q":
            result = k(n.data.numerator) / k(n.data.denominator)
        elif n.op == "neg":
            result = -args[0]
        elif n.op == "add":
            result = args[0] + args[1]
        elif n.op == "mul":
            result = args[0] * args[1]
        elif n.op == "div":
            result = args[0] / args[1]
        elif n.op == "pow":
            result = args[0] ** n.data
        elif n.op in _VARIABLE:
            key = _key(n)
            if key not in variables:
                t = variables[key] = gens.pop()
                equation, pair = None, None
                if n.op == "alg":
                    p = k.zero
                    for c in reversed(n.data.polynomial):
                        p = p * t + c
                    equation = p.numer
                elif n.op == "polyroot":
                    p = k.zero
                    for coefficient in reversed(args):
                        p = p * t + coefficient
                    equation = p.numer
                elif n.op == "root":
                    equation = (t**n.data - args[0]).numer
                elif n.op == "exp":
                    pair = _Pair(args[0], t, False)
                elif n.op in _TRIG:
                    pair = _Pair(imaginary * args[0], t, False)
                elif n.op == "log":
                    pair = _Pair(t, args[0], True)
                elif n.op == "pi":
                    pair = _Pair(imaginary * t, -k.one, True)
                elif n.op == "atan":
                    u = imaginary * args[0]
                    pair = _Pair(2 * imaginary * t, (1 + u) / (1 - u), True)
                steps.append(_Step(n, equation, pair))
            t = variables[key]
            if n.op == "sin":
                result = (t - 1 / t) / (2 * imaginary)
            elif n.op == "cos":
                result = (t + 1 / t) / 2
            else:
                result = t
        else:
            raise ValueError(f"unknown expression operation {n.op}")
        expressions[n] = result
    return _Tower(tuple(steps), expressions[nodes[-1]].numer)


@dataclass(frozen=True, slots=True)
class _Samples:
    coordinates: tuple[acb, ...]
    exponents: tuple[acb, ...]


def _samples(tower: _Tower, values: dict[Node, arb]) -> _Samples:
    """Evaluate coordinates using the real DAG, independently of formal reduction."""
    coords, exps = [], []
    for step in tower.steps:
        n = step.source
        value = values[n]
        if n.op in _TRIG:
            x = values[n.args[0]]
            sin, cos = x.sin_cos()
            coords.append(acb(cos, sin))
            exps.append(acb(0, x))
        else:
            coords.append(acb(value))
            if n.op == "exp":
                exps.append(acb(values[n.args[0]]))
            elif n.op == "log":
                exps.append(acb(value))
            elif n.op == "atan":
                exps.append(acb(0, 2 * value))
            elif n.op == "pi":
                exps.append(acb(0, value))
    return _Samples(tuple(reversed(coords)), tuple(exps))


def _rational(q) -> arb:
    return arb(fmpq(int(q.numerator), int(q.denominator)))


def _nonzero(poly: PolyElement, coords: Sequence[acb]) -> bool:
    """Certify that a localization multiplier is invertible at this point."""
    if poly.is_ground:
        return bool(poly)
    result = acb(0)
    for monomial, coeff in poly.items():
        term = acb(_rational(coeff.x), _rational(coeff.y))
        for v, power in zip(coords, monomial, strict=True):
            if power:
                term *= v**power
        result += term
    return result.is_finite() and not result.contains(0)


def _find(target: PolyElement, equations: list[PolyElement], coords: Sequence[acb]):
    if target.is_ground and target:
        return None
    for cert in quotient_witnesses(target, equations):
        if _nonzero(cert.multiplier, coords):
            if not cert.check(target, equations):
                raise ArithmeticError("polynomial certificate failed verification")
            return cert
    return None


def _linear_form(vector: Vector, exponents: Sequence[acb]) -> acb:
    return sum((z * c for z, c in zip(exponents, vector, strict=True) if c), start=acb(0))


def _equations(pairs: Sequence[_Pair], v: Vector) -> tuple[PolyElement, PolyElement]:
    """Return premise and consequence, with every denominator cleared."""
    k = pairs[-1].z.field
    linear, left, right = k.zero, k.one, k.one
    for pair, c in zip(pairs, v, strict=True):
        if c:
            linear += pair.z * c
            if c > 0:
                left *= pair.w**c
            else:
                right *= pair.w ** (-c)
    product_relation = (left - right).numer
    if pairs[-1].logarithm:
        return product_relation, linear.numer
    return linear.numer, product_relation


def _winding_ok(value: acb) -> bool:
    return value.is_finite() and abs(value.imag) < 6


def verify_zero(nodes: tuple[Node, ...], values: dict[Node, arb], proof: ZeroProof) -> bool:
    """Replay a proof without LLL, enumeration, or Gröbner completion.

    The caller supplies the validated DAG and values recomputed at proof
    precision under workprec. No independence or transcendence claim enters
    the checker.
    """
    tower = compile_tower(nodes)
    samples = _samples(tower, values)
    equations, pairs = [], []
    rels = iter(proof.relations)
    rel = next(rels, None)
    for step in tower.steps:
        if step.equation is not None:
            equations.append(step.equation)
            continue
        pairs.append(step.pair)
        if rel is None or rel.pair != len(pairs) - 1:
            continue
        v = rel.vector
        if len(v) != len(pairs) or not all(type(c) is int for c in v) or v[-1] <= 0:
            return False
        if step.pair.logarithm and not _winding_ok(_linear_form(v, samples.exponents[: len(v)])):
            return False
        premise, consequence = _equations(pairs, v)
        if not rel.premise.check(premise, equations):
            return False
        if not _nonzero(rel.premise.multiplier, samples.coordinates):
            return False
        equations.append(consequence)
        rel = next(rels, None)
    return (
        rel is None
        and proof.conclusion.check(tower.target, equations)
        and _nonzero(proof.conclusion.multiplier, samples.coordinates)
    )


def _linear_relations(rows: dict[int, dict]) -> Iterator[tuple[int, Vector]]:
    """Reduce sparse rational rows with their lifts to original indices."""
    pivots = {}
    for j, row in rows.items():
        lift = [Fraction(0)] * j + [Fraction(1)]
        while row:
            key = max(row)
            leading = row[key]
            if key not in pivots:
                pivots[key] = (
                    {k: a / leading for k, a in row.items()},
                    [a / leading for a in lift],
                )
                break
            basis, previous = pivots[key]
            for k, a in basis.items():
                row[k] = row.get(k, 0) - leading * a
                if not row[k]:
                    del row[k]
            for r, a in enumerate(previous):
                lift[r] -= leading * a
        else:
            scale = lcm(*(a.denominator for a in lift))
            yield j, tuple(int(a * scale) for a in lift)


def _formal_relations(pairs: Sequence[_Pair]) -> dict[int, Vector]:
    """Separate real/imaginary coefficients of polynomial exponents over Q(i)."""
    rows = {}
    for j, pair in enumerate(pairs):
        if not pair.z.denom.is_ground:
            continue
        row = rows[j] = {}
        for mon, c in pair.z.numer.quo_ground(pair.z.denom.LC).items():
            for part, v in enumerate((c.x, c.y)):
                if v:
                    row[mon, part] = Fraction(int(v.numerator), int(v.denominator))
    result = {}
    for j, vector in _linear_relations(rows):
        # An enormous coefficient on π just raises -1 to an integer
        # power. Avoid eagerly expanding powers of other rational functions.
        if all(
            abs(c) <= 4096 or p.w == -p.w.field.one or p.w == p.w.field.one
            for c, p in zip(vector, pairs[: j + 1], strict=True)
        ):
            result[j] = vector
    return result


def _strip(n: int, base: int) -> tuple[int, int]:
    """Remove the largest power of base dividing n in logarithmically many steps."""
    powers = []
    while base <= n and n % base == 0:
        powers.append(base)
        base *= base
    exponent = 0
    for j in reversed(range(len(powers))):
        if n % powers[j] == 0:
            n //= powers[j]
            exponent += 1 << j
    return n, exponent


def _rational_logs(tower: _Tower) -> dict[int, Vector]:
    """GCD-free basis for products of positive rational logarithm arguments.

    A composite basis is sufficient. Every split decreases the product of
    the distinct bases, and pairwise coprime bases have independent prime
    supports. The ordinary product and winding checks still apply.
    """
    nodes = [s.source for s in tower.steps if s.pair is not None]
    values = {
        j: n.args[0].data for j, n in enumerate(nodes) if n.op == "log" and n.args[0].op == "q"
    }
    if len(values) < 2:
        return {}
    factors = {}

    def add(base, row, scale):
        if base == 1:
            return
        powers = factors.setdefault(base, {})
        for index, value in row.items():
            powers[index] = powers.get(index, 0) + value * scale

    for j, q in values.items():
        add(q.numerator, {j: 1}, 1)
        add(q.denominator, {j: 1}, -1)
    while True:
        for a, b in combinations(factors, 2):
            g = gcd(a, b)
            if g > 1:
                break
        else:
            break
        left, right = factors.pop(a), factors.pop(b)
        for n, row in ((a, left), (b, right)):
            rest, power = _strip(n, g)
            add(rest, row, 1)
            add(g, row, power)
    rows = {j: {} for j in values}
    for base, exponents in factors.items():
        for j, power in exponents.items():
            if power:
                rows[j][base] = Fraction(power)
    return {
        j: v
        for j, v in _linear_relations(rows)
        if sum(
            abs(v[k]) * (q.numerator.bit_length() + q.denominator.bit_length())
            for k, q in values.items()
            if k <= j
        )
        <= 4_000_000
    }


def _primitive_vectors(n: int) -> Iterator[Vector]:
    """Fair enumeration with positive last coefficient. No height cutoff."""
    if n == 1:
        yield (1,)
        return
    for h in count(1):
        for prefix in product(range(-h, h + 1), repeat=n - 1):
            for last in range(1, h + 1):
                if max(last, *map(abs, prefix)) == h and gcd(last, *prefix) == 1:
                    yield (*prefix, last)


def _scaled_midpoint(x: arb, shift: int) -> int:
    m, e = map(int, x.mid().man_exp())
    shift += e
    if not m or shift < -abs(m).bit_length():
        return 0
    return m << shift if shift >= 0 else m >> -shift


def _lll(exponents: Sequence[acb], bits: int) -> Iterator[Vector]:
    """Proposals only. Relative scaling bounds lattice size at huge exponents."""
    n = len(exponents)
    if n == 1:
        yield (1,)
        return
    points = [(z.real, z.imag) for z in exponents]
    orders = []
    for point in points:
        for x in point:
            m, e = map(int, x.mid().man_exp())
            if m:
                orders.append(abs(m).bit_length() + e)
    shift = 2 * bits // 3 - max(orders, default=0)
    rows = [
        [int(i == j) for j in range(n)] + [_scaled_midpoint(x, shift) for x in point]
        for i, point in enumerate(points)
    ]
    for row in fmpz_mat(rows).lll().tolist():
        v = tuple(map(int, row[:n]))
        if v[-1] and max(map(abs, v)) <= max(64, 4 * bits):
            sign = 1 if v[-1] > 0 else -1
            g = gcd(*v)
            yield tuple(c * sign // g for c in v)


class Search:
    """Keep exhaustive search progress across successively tighter evaluations."""

    def __init__(self, nodes: tuple[Node, ...], *, use_lll: bool = True):
        self.tower = compile_tower(nodes)
        self.use_lll = use_lll
        self.formal = _formal_relations(self.tower.pairs) | _rational_logs(self.tower)
        size = len(self.tower.pairs)
        self.streams = [_primitive_vectors(i + 1) for i in range(size)]
        self.pending: list[dict[Vector, None]] = [{} for _ in range(size)]

    def attempt(self, values: dict[Node, arb], bits: int) -> ZeroProof | None:
        tower = self.tower
        samples = _samples(tower, values)
        equations, pairs, relations = [], [], []
        # A formal identity needs no exponent relation. Still include the
        # defining algebraic equations in the lift, as in verify_zero.
        if not tower.target:
            equations = [s.equation for s in tower.steps if s.equation is not None]
            return ZeroProof((), next(quotient_witnesses(tower.target, equations)))
        for step in tower.steps:
            if step.equation is not None:
                equations.append(step.equation)
                continue
            j = len(pairs)
            pairs.append(step.pair)
            exponents = samples.exponents[: j + 1]
            candidates = self.pending[j]
            if j in self.formal:
                candidates[self.formal[j]] = None
            if self.use_lll:
                for v in _lll(exponents, bits):
                    candidates[v] = None
            for v in islice(self.streams[j], 48):
                candidates[v] = None
            # Prefer small extension degree over an equally valid equation
            # that leaves many conjugates. For exp(2iπ/7) after exp(iπ/7),
            # squaring the earlier value avoids another degree-seven step.
            for v in sorted(candidates, key=lambda t: (t[-1], sum(map(abs, t)), t)):
                form = _linear_form(v, exponents)
                if not form.contains(0):
                    del candidates[v]
                    continue
                if step.pair.logarithm and not _winding_ok(form):
                    continue
                premise, consequence = _equations(pairs, v)
                if (cert := _find(premise, equations, samples.coordinates)) is not None:
                    relations.append(Relation(j, v, cert))
                    equations.append(consequence)
                    break
        conclusion = _find(tower.target, equations, samples.coordinates)
        if conclusion is None:
            return None
        return ZeroProof(tuple(relations), conclusion)
