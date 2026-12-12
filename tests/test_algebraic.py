from fractions import Fraction as Q
from random import Random

import pytest
import sympy as sp
from flint import fmpz_poly

from schanuel import Algebraic as A
from schanuel import resultant, square_free, subresultants


def test_rational_normalization():
    for c in [0, 1, -3, Q(-3, 11), Q(7, 11), 10**300]:
        x = A(c)
        assert x.rational == c and hash(x) == hash(c)
        assert A(x) == x == c
        assert x + 2 == Q(c) + 2
        assert x - 2 == Q(c) - 2
        assert x * 3 == Q(c) * 3
        assert x / 7 == Q(c) / 7
        assert x.is_real and x.conjugate() == x
    assert A("1.25") == Q(5, 4)
    assert A("0.1") != 0.1


def test_repeated_factors():
    x = fmpz_poly([0, 1])
    p = -6 * (x**2 - 2) ** 3 * (x + 1) ** 2 * (x**2 + 1) ** 4
    coeffs = list(map(int, p.coeffs()))
    c, factors = square_free(coeffs)
    assert c == -6
    assert {m for _, m in factors} == {2, 3, 4}
    roots = A.roots(coeffs)
    assert sum(m for _, m in roots) == p.degree()
    s = A(2).sqrt()
    assert A.real_roots(coeffs) == [(-s, 3), (A(-1), 2), (s, 3)]
    assert A.roots([3]) == []


def test_resultants_and_subresultants():
    assert resultant([-2, 0, 1], [-3, 0, 1]) == 1
    assert resultant([1, 2, 1], [1, 1]) == 0
    assert subresultants([1, 2, 1], [1, 1])[-1] == (1, 1)
    assert subresultants([-2, 0, 1], [-3, 0, 1])[-1] == (-1,)


@pytest.mark.parametrize(
    "p", [[1, 0, 1], [-2, 0, 1], [1, 1, 0, 0, 1], [-7, 3, 0, 0, 0, 1], [1, 0, 0, 0, 0, 0, 1]]
)
def test_independent_root_counts_and_refinement(p):
    roots = A.roots(p)
    assert len(roots) == len(p) - 1
    assert len({x for x, _ in roots}) == len(roots)
    for r, m in roots:
        assert m == 1
        box = r.isolate(35)
        assert box.count() == 1
        re, im = r.enclose(512)
        assert box.real[0] < re.lo <= re.hi < box.real[1]
        if box.imag is None:
            assert im.lo == im.hi == 0
        else:
            assert box.imag[0] < im.lo <= im.hi < box.imag[1]
        assert r.conjugate().conjugate() == r
        assert re.width + im.width < Q(1, 2**500)


def test_nested_radical_and_conjugates():
    s2, s3, s6 = (A(i).sqrt() for i in (2, 3, 6))
    x = (5 + 2 * s6).sqrt()
    assert x.polynomial == (1, 0, -10, 0, 1)
    assert x == s2 + s3
    assert x != s3 - s2
    assert (s3 - s2) * x == 1
    assert 1 / x == s3 - s2
    assert s2 / s3 == s6 / 3
    assert s2**-4 == Q(1, 4)
    assert s2**0 == 1
    assert s2 > 1 and s2 >= A(2).sqrt() and 1 < s2 < 2 and s2 <= 2


def test_complex_arithmetic_and_branch():
    i = A(-1).sqrt()
    z = 2 + 3 * i
    assert i**2 == -1
    assert i != -i and i.conjugate() == -i
    assert z.real == 2 and z.imag == 3
    assert z * z.conjugate() == 13
    assert z / z == 1
    assert 1 / z == z.conjugate() / 13
    assert z.sqrt() ** 2 == z
    u = A(-8).root(3)
    assert u**3 == -8 and u == 1 + i * A(3).sqrt()
    assert A(0).root(7) == 0
    assert (1 + i) ** 8 == 16


def test_separation_well_below_machine_precision():
    n = 1 << 350
    # Two roots near 1 differ by 2 sqrt(2) / n.
    p = [n * n - 2, -2 * n * n, n * n]
    (a, _), (b, _) = A.real_roots(p)
    assert a < 1 < b and a != b
    assert a + b == 2
    assert (b - a) * n == 2 * A(2).sqrt()
    assert a.isolate(32).count() == b.isolate(32).count() == 1


def test_seeded_quadratic_field_arithmetic():
    rng = Random(0xA16)
    for d in (2, 3, 5, 7, 11, 13, 17):
        s = A(d).sqrt()
        for _ in range(10):
            a, b, c, e = (rng.randint(-7, 7) for _ in range(4))
            u, v = a + b * s, c + e * s
            assert u * v == a * c + d * b * e + (a * e + b * c) * s
            assert (u + v) - v == u
            if v:
                assert (u / v) * v == u


def test_irreducible_nonradical_quintic():
    ((r, m),) = A.real_roots([-1, -1, 0, 0, 0, 1])
    assert m == 1 and 1 < r < 2
    assert r**5 - r - 1 == 0
    x = sp.Symbol("x")
    assert sp.Poly.from_list(list(reversed(r.polynomial)), x).is_irreducible


def test_errors():
    with pytest.raises(TypeError):
        A.roots([1.1, 1])
    with pytest.raises(ValueError):
        A.roots([0])
    with pytest.raises(ValueError):
        A(3).root(0)
    with pytest.raises(ZeroDivisionError):
        A(1) / 0
    with pytest.raises(TypeError):
        _ = A(-1).sqrt() < 7
