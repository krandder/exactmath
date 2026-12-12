# Progress and verification

## Design checkpoint

The workspace began with MISSION.md. DESIGN.md records the field, two
kinds of evidence, local ideal membership argument, rounding contract and
test plan. The complex Schanuel statement is a termination assumption.
No implementation checks have run at this checkpoint.

## Phase 1 • certified dyadic intervals

`.venv/bin/pytest -q` passed **47 tests** in 2.24 s. This includes 250
deterministic property cases for rational interval arithmetic, independent
directed MPFR bounds for all six real functions and π (up to 16,384 bits
for π), interior extrema, poles, nested and concurrent precision changes,
and a compact enclosure for exp(10^10). Ruff passed after import fixes.
The low-level interval API raises Indeterminate on a possible pole.
The exact expression layer will resolve these cases. Converting a compact
endpoint to a Fraction can require space proportional to the binary exponent.

## Phase 2 • algebraic closure of the rationals

`.venv/bin/pytest -q` passed **61 tests** in 2.05 s. Ruff passed.
Algebraic values carry primitive irreducible polynomials and selected
conjugates. FLINT resultants, factorization and certified complex boxes
handle arithmetic. Independent Sturm and Collins–Krandick counts verified
isolating boxes. Tests cover repeated roots, two roots separated by
2√2 · 2⁻³⁵⁰, complex branches, 70 seeded quadratic-field trials,
√(5 + 2√6) = √2 + √3 and the real root of x⁵ − x − 1.
Resultant degree can grow multiplicatively. This layer is unconditional.
