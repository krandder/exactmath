from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction as Q
from random import Random

import pytest

from schanuel import (
    Algebraic,
    Complex,
    DomainError,
    Ordering,
    Real,
    acos,
    asin,
    atan,
    cmp,
    cos,
    cosh,
    e,
    exp,
    i,
    log,
    pi,
    root,
    sin,
    sinh,
    sqrt,
    tan,
    tanh,
)
from schanuel.ball import workprec
from schanuel.graph import evaluate, ordered
from schanuel.ideal import quotient_witnesses
from schanuel.tower import Relation, ZeroProof, _equations, compile_tower, verify_zero


def hidden_zero():
    return log(2) + log(3) - log(6)


@pytest.mark.parametrize(
    "x",
    [
        hidden_zero(),
        log(1 + pi) + log(1 + e) - log((1 + pi) * (1 + e)),
        log((3 + sqrt(5)) / 2) - 2 * log((1 + sqrt(5)) / 2),
        log(exp(pi)) - pi,
        exp(3 * log(2)) - 8,
        exp(log(2) + log(3) + log(7)) - 42,
        exp(exp(log(2))) - e**2,
        exp(log(exp(log(pi) + e)) - e) - pi,
        exp(exp(1) + exp(2)) - exp(e) * exp(e**2),
        exp(sqrt(8) / 2) - exp(sqrt(2)),
        exp(2 * log(3) / 5) - root(9, 5),
        sqrt(5 + 2 * sqrt(6)) - sqrt(2) - sqrt(3),
        sqrt((e + pi) ** 2) - (e + pi),
        (sqrt(pi + e) + sqrt(e + log(2))) ** 2
        - (pi + 2 * e + log(2) + 2 * sqrt((pi + e) * (e + log(2)))),
        sin(pi),
        cos(pi / 2),
        cos(pi / 5) - (1 + sqrt(5)) / 4,
        sin(pi / 7) ** 2 + sin(2 * pi / 7) ** 2 + sin(3 * pi / 7) ** 2 - Real(7) / 4,
        sin(pi + Real("1/3")) + sin("1/3"),
        sin(atan(3)) - 3 / sqrt(10),
        sin(3 * exp(2)) - (3 * sin(e**2) - 4 * sin(e**2) ** 3),
        sin(pi + e) ** 2 + cos(pi + e) ** 2 - 1,
        atan(Q(1, 2)) + atan(Q(1, 3)) - pi / 4,
        16 * atan(Q(1, 5)) - 4 * atan(Q(1, 239)) - pi,
        asin(Q(1, 2)) - pi / 6,
        acos(Q(1, 2)) - pi / 3,
        tan(pi / 4) - 1,
        sinh(e) ** 2 - cosh(e) ** 2 + 1,
        tanh(1) - (e**2 - 1) / (e**2 + 1),
        sin((10**300 + 3) * pi),
        cos((10**300 + 3) * pi) + 1,
    ],
)
def test_closed_form_identities(x):
    d = x.decide()
    assert d.sign == 0 and d.method == "tower"
    assert d.proof is not None and d.verify(x)


def test_exhaustive_search_really_works_without_lll():
    # A nonrational argument bypasses the GCD-free rational-log shortcut.
    # Make the first argument a root, so the earlier prefix has no exp pair.
    a = 1 + sqrt(2)
    x = 13 * log(a) - log(a**13)
    decision = x.decide(use_lll=False)
    assert decision.verify(x) and decision.sign == 0
    assert decision.enclosure.bits > 192
    assert decision.proof.relations[-1].vector == (-13, 1)


def test_no_tolerance_for_nearly_dependent_forms():
    eps = Q(1, 2**4096)
    for x, expected in [
        (hidden_zero() + eps, 1),
        (hidden_zero() - eps, -1),
        (log(1 + eps), 1),
        (sin(pi + eps), -1),
        (exp(pi * sqrt(163)) - 262537412640768744, -1),
        (exp(pi * sqrt(163)) - 262537412640768743, 1),
        (cos(pi / 5) - (1 + sqrt(5)) / 4 + eps, 1),
    ]:
        d = x.decide()
        assert d.enclosure.sign == d.sign == expected
        assert d.proof is None and d.verify(x)
        assert not replace(d, sign=-expected).verify(x)


def test_algebraic_inputs_and_irrational_quotients():
    ((a, _),) = Algebraic.real_roots([-1, -1, 0, 0, 0, 1])
    x = Real(a)
    assert x**5 - x - 1 == 0
    assert exp(x**5) == exp(x + 1)
    assert (sqrt(2) + sqrt(3)).algebraic() == Algebraic(2).sqrt() + Algebraic(3).sqrt()
    with pytest.raises(ValueError):
        pi.algebraic()
    assert 1 / (sqrt(3) - sqrt(2)) == sqrt(3) + sqrt(2)
    assert exp(log(pi + 1) / 2) == sqrt(pi + 1)
    assert log(pi + 1) / (log(pi + 1) + pi) + pi / (log(pi + 1) + pi) == 1


def test_verified_local_multiplier_is_necessary():
    x = sqrt(5 + 2 * sqrt(6)) - sqrt(2) - sqrt(3)
    d = x.decide()
    proof = d.proof
    assert not proof.conclusion.multiplier.is_ground
    assert d.verify(x)
    bad = replace(proof.conclusion, multiplier=proof.conclusion.multiplier.ring.zero)
    assert not replace(d, proof=replace(proof, conclusion=bad)).verify(x)
    assert not replace(
        d, proof=replace(proof, conclusion=replace(proof.conclusion, coefficients=()))
    ).verify(x)


def test_relation_tampering():
    x = hidden_zero()
    d = x.decide()
    (rel,) = d.proof.relations
    for v in [(-1, -1, 2), (-1, -1, 0), (1, 1, -1), (-1, 1)]:
        bad = replace(d.proof, relations=(replace(rel, vector=v),))
        assert not replace(d, proof=bad).verify(x)
    assert not d.verify(x + 1)
    assert not replace(d, proof=None).verify(x)


def test_reject_full_turn_even_with_perfect_polynomial_identities():
    # 4 atan(1) + π = 2π. Exponentiating loses the full turn.
    x = 4 * atan(1) + pi
    nodes = ordered(x._node)
    t = compile_tower(nodes)
    v = (2, 1)
    premise, consequence = _equations(t.pairs, v)
    assert not premise
    rel = Relation(1, v, next(quotient_witnesses(premise, [])))
    conclusion = next(quotient_witnesses(t.target, [consequence]))
    assert conclusion.check(t.target, [consequence])
    with workprec(128):
        assert not verify_zero(nodes, evaluate(nodes, 128), ZeroProof((rel,), conclusion))


def test_localization_rejects_wrong_conjugate_even_if_lift_is_valid():
    x = sqrt(2) + Real(Algebraic(2).sqrt())
    nodes = ordered(x._node)
    t = compile_tower(nodes)
    eqs = [s.equation for s in t.steps]
    # A valid polynomial lift still needs H nonzero at the chosen branch.
    lifts = list(quotient_witnesses(t.target, eqs))
    assert lifts
    with workprec(128):
        for w in lifts:
            assert w.check(t.target, eqs)
            assert not verify_zero(nodes, evaluate(nodes, 128), ZeroProof((), w))


def test_poles_and_hidden_domain_boundaries():
    z = hidden_zero()
    for op in (
        lambda: log(z),
        lambda: log(-1),
        lambda: sqrt(-pi),
        lambda: asin(1 + Q(1, 2**500)),
        lambda: acos(-2),
        lambda: tan(pi / 2),
        lambda: tan(3 * pi / 2),
        lambda: Real(Algebraic(-1).sqrt()),
        lambda: (-Real(2)) ** pi,
    ):
        with pytest.raises(DomainError):
            op()
    for op in (lambda: 1 / z, lambda: z / z, lambda: 0 / sin(pi), lambda: z**-1):
        with pytest.raises(ZeroDivisionError):
            op()
    assert sqrt(z) == root(z, 3) == 0
    assert acos(1 + z) == 0 and asin(-1 + z) == -pi / 2
    assert root(-8, 3) == -2 and Real(-8) ** Q(2, 3) == 4
    assert root(-2, 3) ** 3 == -2
    assert (Real(2) ** Q(-1, 2)) ** 2 == Q(1, 2)
    assert (2 ** log(3)) == exp(log(2) * log(3))
    assert log(z + Q(1, 2**1200)).sign() < 0
    assert (1 / (z + Q(1, 2**1200))).enclose(32).contains(1 << 1200)


def test_validation_and_comparison():
    with pytest.raises(TypeError):
        Real(0.1)
    with pytest.raises(DomainError):
        Real.from_float(float("inf"))
    with pytest.raises(ValueError):
        Real(7).root(0)
    with pytest.raises(ValueError):
        pi.ball(0)
    assert Real.from_float(0.1) > Real("0.1")
    assert cmp(pi, e) is Ordering.Greater
    assert cmp(atan(1) * 4, pi) is Ordering.Equal
    assert cmp(Real("-0.2"), 0) is Ordering.Less
    assert -pi <= -3 < e <= 3 and abs(-e) == e
    assert not hidden_zero() and bool(pi)
    assert Real("123.0045").rational == Q(1230045, 10000)


def test_accuracy_shared_graph_and_precision_recovery():
    small = hidden_zero() + Q(1, 2**1000)
    x = log(small) + 1000 * log(2)
    assert x.ball(360).width <= Q(1, 1 << 360)
    assert x == 0
    y = pi
    for _ in range(2000):
        y = y + y
    assert len(ordered(y._node)) == 2001
    assert y.enclose(128).lower.order() == 2001
    assert len(str(y)) < 100000


def test_concurrent_uncached_symbolic_decisions():
    vals = [log(2 * j) - log(j) - log(2) for j in range(2, 22)]
    with ThreadPoolExecutor(5) as pool:
        assert all(pool.map(lambda x: x.decide().verify(x), vals))


def test_seeded_multiplicative_and_additive_relations():
    rng = Random(2707)
    for _ in range(24):
        a, b = rng.sample(range(2, 80), 2)
        assert log(a * b) == log(a) + log(b)
        assert exp(Q(a + b, 7)) == exp(Q(a, 7)) * exp(Q(b, 7))


def test_complex_branches():
    assert exp(i * pi) == -1
    assert log(Complex(-2)) == Complex(log(2), pi)
    assert log(exp(3 * pi * i)) == i * pi
    assert log(exp(-pi * i)) == i * pi
    assert log(exp(5 * pi * i / 2)) == pi * i / 2
    assert sqrt(-i * 2) == 1 - i
    assert root(Complex(-8), 3) == 1 + i * sqrt(3)
    for x, y in [(1, 2), (-1, 2), (-1, -2), (1, -2), (0, -2), (-3, 0)]:
        z = Complex(x, y)
        assert exp(log(z)) == z
        assert sqrt(z) ** 2 == z
        assert z.conjugate() * z == x * x + y * y
        assert (1 / z) * z == 1
    assert Complex(Algebraic(-1).sqrt()) == i
    assert cos(i) == cosh(1)
    assert sin(i) == i * sinh(1)
    assert atan(Complex(1)) == pi / 4
    with pytest.raises(DomainError):
        log(Complex(0))
    with pytest.raises(DomainError):
        Complex().arg()
    with pytest.raises(ZeroDivisionError):
        1 / Complex(hidden_zero(), sin(pi))


def test_both_sides_of_complex_cut():
    tiny = Q(1, 1 << 1024)
    upper = log(Complex(-1, hidden_zero() + tiny))
    lower = log(Complex(-1, hidden_zero() - tiny))
    assert upper.imag > 3 and lower.imag < -3
    assert upper.imag < pi and lower.imag > -pi
    assert lower == upper.conjugate()


def test_gcd_free_rational_logarithms_without_lattice_search():
    for exponent in [13, 100_000]:
        x = log(2**exponent) - exponent * log(2)
        d = x.decide(use_lll=False)
        assert d.sign == 0 and d.verify(x)
        assert d.enclosure.bits == 192 and d.proof.relations[0].vector == (-1, exponent)
    a, b, c = Q(12, 25), Q(7, 15), Q(13, 27)
    x = log(a**201 * b**337 / c**72) - 201 * log(a) - 337 * log(b) + 72 * log(c)
    d = x.decide(use_lll=False)
    assert d.sign == 0 and d.verify(x) and d.enclosure.bits == 192
    assert d.proof.relations[-1].vector == (1, -201, -337, 72)
    assert (x - Q(1, 1 << 1200)).sign() == -1


def test_gcd_free_relations_against_independent_prime_vectors():
    from sympy import Matrix, factorint

    from schanuel.tower import _rational_logs

    rng = Random(1779)
    for _ in range(30):
        values = list(dict.fromkeys(Q(rng.randint(2, 36), rng.randint(2, 36)) for _ in range(8)))
        values = [x for x in values if x != 1]
        values.append(values[0] ** 3 * values[1] ** 2)
        values = list(dict.fromkeys(q for q in values if q != 1))
        graph = sum((log(q) for q in values), start=Real(0))
        proposals = _rational_logs(compile_tower(ordered(graph._node)))
        primes = sorted({int(p) for q in values for p in factorint(q.numerator * q.denominator)})
        matrix = Matrix(
            [
                [
                    factorint(q.numerator).get(p, 0) - factorint(q.denominator).get(p, 0)
                    for p in primes
                ]
                for q in values
            ]
        )
        assert len(proposals) == len(values) - matrix.rank()
        for j, v in proposals.items():
            assert v[j] > 0 and len(v) == j + 1
            product = Q(1)
            for q, power in zip(values[: j + 1], v, strict=True):
                product *= q**power
            assert product == 1
