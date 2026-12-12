import math
import struct
from fractions import Fraction as Q
from random import Random

import gmpy2 as mp
import pytest

from schanuel import Real, Rounding, atan, cos, exp, log, pi, sin, sqrt
from schanuel.rounding import BINARY32, BINARY64

EVEN = Rounding.NEAREST_EVEN
AWAY = Rounding.NEAREST_AWAY
UP = Rounding.TOWARD_POSITIVE
DOWN = Rounding.TOWARD_NEGATIVE
ZERO = Rounding.TOWARD_ZERO

MP_MODES = {EVEN: mp.RoundToNearest, UP: mp.RoundUp, DOWN: mp.RoundDown, ZERO: mp.RoundToZero}


def bits(x, size, mode=EVEN):
    return x.to_f32_bits(mode) if size == 32 else x.to_f64_bits(mode)


def pack(x, size):
    return int.from_bytes(struct.pack(">f" if size == 32 else ">d", x), "big")


def unpack(code, size):
    return struct.unpack(">f" if size == 32 else ">d", code.to_bytes(size // 8, "big"))[0]


def mpfr_bits(q, size, mode):
    with mp.context(mp.ieee(size), round=MP_MODES[mode]):
        r = mp.mpfr(mp.mpq(q.numerator, q.denominator))
    return pack(float(r), size)


@pytest.mark.parametrize("size", [32, 64])
@pytest.mark.parametrize("mode", MP_MODES)
def test_seeded_mpfr_ieee_differential(size, mode):
    rng = Random(4711 + size)
    limit = 180 if size == 32 else 1120
    for _ in range(1250):
        q = Q(rng.randrange(1, 2**123), rng.randrange(1, 2**123)) * Q(2) ** rng.randint(
            -limit, limit
        )
        if rng.getrandbits(1):
            q = -q
        assert bits(Real(q), size, mode) == mpfr_bits(q, size, mode)


@pytest.mark.parametrize("fmt", [BINARY32, BINARY64])
def test_adjacency_midpoint_oracle(fmt):
    # Decode raw bits using struct. No library exponent or rounding logic is
    # used to produce the rational test values or their expected encodings.
    size = fmt.total
    rng = Random(size + 37)
    starts = [0, 1, 2, 3, fmt.infinity - 3, fmt.infinity - 2, fmt.infinity - 1]
    for exponent in [1, 2, fmt.emax - 1, fmt.emax, fmt.emax + 1, 2 * fmt.emax]:
        starts.extend((exponent << fmt.fraction) + i for i in (-2, -1, 0, 1, 2))
    starts.extend(rng.randrange(fmt.infinity - 1) for _ in range(250))
    for code in starts:
        lo = Q.from_float(unpack(code, size))
        hi = (
            Q.from_float(unpack(code + 1, size))
            if code + 1 < fmt.infinity
            else Q(2) ** (fmt.emax + 1)
        )
        midpoint = (lo + hi) / 2
        gap = (hi - lo) / 2**90
        for sign in (-1, 1):
            prefix = fmt.sign_bit if sign < 0 else 0
            for shift in (-1, 0, 1):
                x = Real(sign * (midpoint + shift * gap))
                for mode, bump in [
                    (EVEN, shift > 0 or (shift == 0 and code % 2)),
                    (AWAY, shift >= 0),
                    (UP, sign > 0),
                    (DOWN, sign < 0),
                    (ZERO, False),
                ]:
                    assert bits(x, size, mode) == prefix | (code + int(bump))


@pytest.mark.parametrize("fmt", [BINARY32, BINARY64])
def test_every_normal_binade_transition(fmt):
    for exponent in range(1, 2 * fmt.emax + 1):
        code = exponent << fmt.fraction
        q = Q.from_float(unpack(code, fmt.total))
        previous = Q.from_float(unpack(code - 1, fmt.total))
        x = Real((previous + q) / 2)
        assert bits(x, fmt.total) == code
        assert bits(-x, fmt.total) == fmt.sign_bit | code
        assert bits(x, fmt.total, ZERO) == code - 1
        assert bits(Real(q), fmt.total, UP) == code


@pytest.mark.parametrize("fmt", [BINARY32, BINARY64])
def test_symbolically_hidden_boundaries(fmt):
    # Intervals continue to straddle these boundaries at every precision.
    zero = log(2) + log(3) - log(6)
    one = fmt.emax << fmt.fraction
    for code in [0, 1, (1 << fmt.fraction) - 1, one, one + 1, fmt.infinity - 1]:
        lo, hi = fmt.value(code), fmt.value(code + 1)
        x = zero + (lo + hi) / 2
        assert bits(x, fmt.total) == code + code % 2
        assert bits(-x, fmt.total) == fmt.sign_bit | (code + code % 2)
        assert bits(x, fmt.total, AWAY) == code + 1
        assert bits(x, fmt.total, UP) == code + 1
        assert bits(x, fmt.total, DOWN) == code
        if code:
            assert bits(zero + lo, fmt.total, UP) == code
            assert bits(zero + lo, fmt.total, DOWN) == code
    eps = Q(1, 2**2048)
    for sign in (-1, 1):
        x = zero + 1 + Q(1, 2 ** (fmt.fraction + 1)) + sign * eps
        assert bits(x, fmt.total) == one + int(sign > 0)


@pytest.mark.parametrize("fmt", [BINARY32, BINARY64])
def test_signed_zero_and_extreme_exponents(fmt):
    for z in [Real(0), sin(pi), 4 * atan(1) - pi]:
        for mode in Rounding:
            assert bits(z, fmt.total, mode) == 0
    for x in [Real(Q(1, 2**100000)), exp(-(10**10))]:
        assert bits(x, fmt.total) == 0
        assert bits(-x, fmt.total) == fmt.sign_bit
        assert bits(-x, fmt.total, UP) == fmt.sign_bit
        assert bits(-x, fmt.total, DOWN) == fmt.sign_bit + 1
        assert bits(x, fmt.total, UP) == 1
    for y in [Real(1 << 100000), exp(10**10)]:
        assert bits(y, fmt.total) == fmt.infinity
        assert bits(y, fmt.total, DOWN) == fmt.infinity - 1
        assert bits(-y, fmt.total, UP) == fmt.sign_bit | (fmt.infinity - 1)
        assert bits(-y, fmt.total, DOWN) == fmt.sign_bit | fmt.infinity
        assert bits(y, fmt.total, ZERO) == fmt.infinity - 1


def test_double_rounding_trap():
    # First rounding to binary64 would give exactly the lower, even midpoint.
    x = Real(1) + Q(1, 2**24) + Q(1, 2**100)
    assert pack(x.to_f64(), 32) == 0x3F800000
    assert x.to_f32_bits() == 0x3F800001
    assert pack(x.to_f32(), 32) == 0x3F800001


def test_known_encodings():
    assert pi.to_f64_bits() == 0x400921FB54442D18
    assert pi.to_f32_bits() == 0x40490FDB
    assert (-pi).to_f64_bits() == 0xC00921FB54442D18
    assert sqrt(2).to_f64_bits() == 0x3FF6A09E667F3BCD
    assert float(pi) == math.pi
    assert math.copysign(1, (-exp(-10000)).to_f64()) == -1
    assert math.isinf(exp(10000).to_f32())
    with pytest.raises(ValueError):
        pi.to_f64("convenient")


@pytest.mark.parametrize("size", [32, 64])
@pytest.mark.parametrize("mode", MP_MODES)
def test_direct_transcendental_mpfr(size, mode):
    rng = Random(size + 71)
    for _ in range(32):
        q = Q(rng.randint(1, 2**15), 256)
        for func, oracle in [
            (sqrt, mp.sqrt),
            (log, mp.log),
            (exp, mp.exp),
            (sin, mp.sin),
            (cos, mp.cos),
            (atan, mp.atan),
        ]:
            with mp.context(mp.ieee(size), round=MP_MODES[mode]):
                ref = oracle(mp.mpfr(mp.mpq(q.numerator, q.denominator)))
            assert bits(func(q), size, mode) == pack(float(ref), size)


@pytest.mark.parametrize("fmt", [BINARY32, BINARY64])
def test_shortest_round_trips(fmt):
    rng = Random(333)
    codes = [1, 2, 3, (1 << fmt.fraction) - 1, 1 << fmt.fraction, fmt.infinity - 1]
    codes += [rng.randrange(1, fmt.infinity) for _ in range(350)]
    for code in codes:
        if rng.getrandbits(1):
            code |= fmt.sign_bit
        flt = unpack(code, fmt.total)
        x = Real.from_float(flt)
        text = x.shortest_f32() if fmt.total == 32 else x.shortest_f64()
        assert bits(Real(text), fmt.total) == code
        if fmt.total == 64:
            # CPython supplies a separate shortest binary64 implementation.
            assert Q(text) == Q(repr(flt))
    assert Real("0.1").shortest_f64() == "0.1"
    assert pi.shortest_f32() == "3.1415927"
    assert exp(1000).shortest_f64() == "inf"
    assert (-exp(-1000)).shortest_f64() == "-0"


def test_imported_negative_zero_round_trips_without_affecting_math():
    for x in (Real.from_float(-0.0), Real("-0.0000"), -Real(0), Real(Real("-0"))):
        assert x == 0 and x.is_zero() and not x
        for mode in Rounding:
            assert x.to_f32_bits(mode) == 0x80000000
            assert x.to_f64_bits(mode) == 0x8000000000000000
        assert x.to_fixed(2) == "-0.00"
        assert x.shortest_f64() == "-0"
        assert Real(x.shortest_f32()).to_f32_bits() == 0x80000000
        assert x.to_scientific(3) == "-0.00e+0"
        assert abs(x).to_f64_bits() == (-x).to_f64_bits() == 0
    assert (Real(0) - Real(0)).to_f32_bits() == 0
