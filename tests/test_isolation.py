"""Sturm isolation in a previously constructed field of elementary constants."""

from fractions import Fraction as Q
from random import Random

import pytest

from schanuel import Real, e, exp, log, parse, pi, real_roots, root, sin, sqrt
from schanuel.cli import main


def multiply(f, g):
    out = [Real(0)] * (len(f) + len(g) - 1)
    for i, a in enumerate(f):
        for j, b in enumerate(g):
            out[i + j] += a * b
    return out


def evaluate(coefficients, x):
    y = Real(0)
    for c in reversed(coefficients):
        y = y * x + c
    return y


def check_zero(z):
    d = z.decide()
    assert d.sign == 0 and d.verify(z)
    assert not d.verify(z + 1)


def test_quintic_over_pi():
    coefficients = [-pi, -1, 0, 0, 0, 1]
    ((a, m),) = real_roots(coefficients)
    assert m == 1 and 1 < a < 2
    assert a.to_fixed(25) == "1.3504839619560932050029717"
    assert a.to_f64() == 1.3504839619560932
    check_zero(evaluate(coefficients, a))
    check_zero(exp(log(a)) - a)
    check_zero(log(a**5 - a) - log(pi))
    # Independent sign check at both rational endpoints, using monotonicity.
    box = a.ball(4096)
    assert box.width < Q(1, 1 << 4095)
    assert evaluate(coefficients, Real(box.lo)) < 0 < evaluate(coefficients, Real(box.hi))


@pytest.mark.parametrize("parameter", [pi, e, log(2), sqrt(2), exp(sqrt(2)), 1 / (1 + pi)])
def test_opposite_conjugates_and_rational_functions(parameter):
    (a, m), (b, n) = real_roots([-parameter, 0, 1])
    assert (m, n) == (1, 1)
    assert a < 0 < b
    check_zero(a + b)
    check_zero(b - sqrt(parameter))
    check_zero(a**2 - parameter)
    assert a != sqrt(parameter)
    assert b.to_f32_bits() == sqrt(parameter).to_f32_bits()
    assert real_roots([parameter, 0, 1]) == []


def test_nonmonic_and_nested_extensions():
    ((a, m),) = real_roots([-pi * e, 0, 0, pi])
    assert m == 1 and a == root(e, 3)
    (b, _), (c, _) = real_roots([-a, 0, 1])
    assert b < 0 < c
    check_zero(c**6 - e)
    check_zero(b * c + a)
    check_zero(sin(2 * c) - 2 * sin(c) * (c.cos()))


def test_multiple_roots_hidden_zeros_and_degree_drop():
    hidden = log(2) + log(3) - log(6)
    assert real_roots([pi**2, -2 * pi, 1, hidden]) == [(pi, 2)]
    assert real_roots([0, -pi, 0, 1]) == [(-sqrt(pi), 1), (0, 1), (sqrt(pi), 1)]
    assert real_roots([hidden, hidden, -pi, 1]) == [(0, 2), (pi, 1)]
    assert real_roots([hidden, pi]) == [(0, 1)]
    assert real_roots([pi, hidden]) == []
    assert real_roots([e, -1, 0, 0]) == [(e, 1)]
    for p in [[], [hidden], [0, hidden, 0]]:
        with pytest.raises(ValueError, match="zero polynomial"):
            real_roots(p)


def test_multiple_square_free_factors():
    f = [-pi, 0, 1]
    g = [-1, 1]
    p = multiply(multiply(f, f), multiply(multiply(g, g), g))
    roots = real_roots(p)
    assert roots == [(-sqrt(pi), 2), (1, 3), (sqrt(pi), 2)]
    for x, _ in roots:
        check_zero(evaluate(p, x))


def test_exact_midpoint_and_close_real_roots():
    p = multiply([-1, 1], [-pi, 1])
    (one, _), (other, _) = real_roots(p)
    assert one == 1 and other == pi
    assert one.ball(500).contains(1)
    assert one.to_fixed(50) == "1." + "0" * 50
    gap = Q(1, 2**160)
    (a, _), (b, _) = real_roots([pi**2 - gap**2, -2 * pi, 1])
    assert a < pi < b and a == pi - gap and b == pi + gap
    assert a.ball(512).hi < b.ball(512).lo


def test_rational_fast_path_and_cli(capsys):
    assert real_roots([Q(-1, 2), 0, Q(1, 8)]) == [(-2, 1), (2, 1)]
    assert real_roots([1, 0, 2]) == []
    assert real_roots([4]) == []
    assert parse("alg(1,-pi,0,1)") == sqrt(pi)
    assert main(["alg(0,-pi,-1,0,0,0,1)", "--fixed", "8"]) == 0
    assert capsys.readouterr().out == "1.35048396\n"
    with pytest.raises(ValueError, match="out of range"):
        parse("alg(2,-pi,0,1)")


def test_generated_translations_of_known_roots():
    rng = Random(5172)
    for _ in range(12):
        a, b = sorted(rng.sample(range(-9, 10), 2))
        p = multiply([a - pi, 1], [b - pi, 1])
        roots = real_roots(iter(p))
        assert roots == [(pi - b, 1), (pi - a, 1)]
        assert [x.to_fixed(60) for x, _ in roots] == [(pi - k).to_fixed(60) for k in [b, a]]
