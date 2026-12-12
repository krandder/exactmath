from dataclasses import replace

from sympy import QQ_I
from sympy.polys.rings import ring

from schanuel.ideal import quotient_witnesses

R, x, y, z = ring("x,y,z", QQ_I)


def test_local_membership_requires_selected_component():
    # On the (x,y) = (√2,√2) branch, x-y vanishes and x+y does not.
    eqs = (x**2 - 2, y**2 - 2)
    p = x - y
    witnesses = list(quotient_witnesses(p, eqs))
    assert all(w.check(p, eqs) for w in witnesses)
    assert any(w.multiplier.rem([x - y, y * y - 2]) for w in witnesses)
    assert all(not w.multiplier.rem([x + y, y * y - 2]) for w in witnesses)


def test_complex_coefficients():
    i = QQ_I(0, 1)
    eqs = [x**2 + 1]
    p = x - i
    ws = list(quotient_witnesses(p, eqs))
    assert any(w.multiplier.evaluate(x, i) for w in ws)
    assert all(w.check(p, eqs) for w in ws)
    assert all(not w.multiplier.evaluate(x, -i) for w in ws)


def test_multiple_components_and_unrelated_variables():
    eqs = [x * y, x * z]
    witnesses = list(quotient_witnesses(x, eqs))
    assert all(w.check(x, eqs) for w in witnesses)
    assert any(w.multiplier.rem([x, y]) for w in witnesses)
    assert any(w.multiplier.rem([x, z]) for w in witnesses)
    assert all(not w.multiplier.rem([y, z]) for w in witnesses)


def test_nontrivial_elimination_and_tampering():
    eqs = [x * y - 1, x * z - 1]
    p = y - z
    w = next(quotient_witnesses(p, eqs))
    assert w.check(p, eqs)
    assert not w.check(p + 1, eqs)
    assert not replace(w, multiplier=R.zero).check(p, eqs)
    assert not replace(w, coefficients=()).check(p, eqs)


def test_identity_and_empty_ideal():
    assert next(quotient_witnesses(R.zero, [])).check(R.zero, [])
    assert not list(quotient_witnesses(x, []))
    eqs = [x - y, y - z]
    w = next(quotient_witnesses(x - z, eqs))
    assert w.multiplier == R.one and w.check(x - z, eqs)
