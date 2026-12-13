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

## Phase 3 • elementary towers

`.venv/bin/pytest -q` passed **111 tests** in 8.00 s. Ruff passed.
The adaptive DAG, real domain checks, complex principal branches, exact
row reduction, LLL proposals, fair search and tracked Gröbner lifts are
implemented. Decisions replay independently of relation search. The suite
rejects a full-turn logarithm relation, an identity supported only on a
wrong conjugate, and altered certificates. It proves the two arctangent
formulas, cos(π/5), a seventh-angle sum, nested log/exp and radical
relations, and sin((10^300 + 3)π). Disabling LLL still found the height-13
logarithm relation in a later pass. Near-zero perturbations of 2⁻⁴⁰⁹⁶
were separated with the correct signs.

A slow seventh-angle test exposed redundant high-degree extensions.
The solver now tries lower-degree relations first. Worst-case elimination
and exhaustive search remain expensive. Termination for arbitrary finite
inputs in the documented fragment is conditional on complex Schanuel.
Each accepted proof uses only exact identities and certified enclosures.

## Phase 4 • exact comparison, formatting and IEEE 754

`.venv/bin/pytest -q --durations=8` passed **189 tests** in 7.26 s.
Ruff passed. Direct binary32 and binary64 encoders support nearest-even,
nearest-away, toward zero and both directed modes. Tests include 10,000
seeded rational conversions and 1,536 elementary-function conversions
against MPFR, every normal binade transition, both signs around midpoint
ties, subnormal and overflow boundaries, and a binary32 double-rounding
trap. Exact real zero encodes as +0. Negative nonzero underflow retains −0.

Fixed-place and significant-digit output support bases 2 through 36.
The first 12,000 fractional places of π, rounded, agreed with both
directed MPFR bounds. Recurring rationals and shortest nearest-even
round-trip strings are available. Scientific output handles exp(±10^10)
without materializing the full integer. Fixed output and recurring
expansions can be inherently large.

## Phase 5 • command line, adversarial tests and benchmarks

`.venv/bin/pytest -q` passed **277 tests**. A separate branch-coverage run
also passed 277 tests and reported 94% combined coverage. The independent
module-quotient check agreed on all 50 generated polynomial systems.
`.venv/bin/python benchmarks/stress.py` with seed 167354 passed **160,000**
MPFR bit comparisons, 240 generated identity replays and 22 nonzero
perturbations. The seven examples in `.venv/bin/schanuel --demo` replayed.
The suite covers 100,000-bit cancellation, argument reduction at 2^50000,
20 successive exp/log inversions, exact decimal parsing beyond 4,300 digits
and deliberately malformed input. Signed zero literals and imported −0.0
now retain their sign on conversion while remaining equal to zero.

A 17-gon cosine identity took about 30 s by general elimination. Exact
cyclotomic conjugate selection and intermediate minimal polynomials reduced
a cold decision to about 20 ms. The same optimization skips general
elimination on the perturbed nonzero case while still requiring a sign ball.
See benchmarks/results.json for nine-batch measurements. This first run
overlapped the coverage run. Medians included 5.21 ms for 10,000 decimal
places of π, 12.19 ms for the logarithm identity and 17.72 ms for the hard
binary64 conversion. Timings depend on the host and caches.

At this checkpoint, general polynomial roots over earlier transcendental
expressions remain outside the implemented language. The next extension
will use square-free factors and Sturm counts to adjoin such real roots.

## Extension • real polynomial roots in elementary towers

`.venv/bin/pytest -q --durations=8` passed **290 tests** in 21.92 s.
Ruff passed. The real root constructor now accepts coefficients from any
earlier real tower. Tests exercise repeated and vanishing factors, a leading
coefficient hidden by a log identity, roots separated by 2⁻¹⁵⁹, both
conjugates of √π, nested extensions, and the unique real root of x⁵ − x − π.
The last root passed a 4,096-bit bracket check against independent endpoint
signs and its defining identity replayed. Exact polynomial GCDs can produce
large intermediate expressions. Only real roots are isolated over general
elementary coefficients. Complex algebraic roots over Q remain supported.

## Practical API • exact decimals and comparison with a precision budget

`.venv/bin/pytest -q --durations=8` passed **311 tests** in 14.83 s.
Ruff passed. Decimal inputs, built-in round, fixed/scientific f-strings and
percent formatting now use exact arithmetic. `try_sign` and `try_cmp` cap
the precision requested for numerical evaluation and return None when
unresolved. A test forbids symbolic search and unbounded refinement on this
path. The cap does not bound wall time, earlier construction or native root
isolation. Speculative refinement before elimination now targets large
inputs. The close-roots test exposed unnecessary bisection after interval
Newton had already certified a convergent result. After the fix its runtime
fell from 8.01 s to below the slowest eight tests (0.44 s on this run).

## Calculator • ordinary notation and exact reuse

`.venv/bin/pytest -q --durations=6` passed **372 tests** in 11.18 s.
Ruff passed. `calc("15% of 80")` returns "12" and `calc("0.1 + 0.2 = 0.3")`
returns True. Tested pasted math symbols, degree angles, superscripts,
implicit multiplication, negative inputs, typo hints, scripted input,
JSON and proof replay for comparisons. The interactive prompt keeps the
previous exact value as `ans` across errors and display changes. A session
showing 1/3 as 0.33 still gives 1.00 when multiplying ans by 3.
The default decimal display now uses 20 significant digits for nonterminating
values and scientific notation for extreme magnitudes. Use --places to set
a fixed decimal scale. The display is a string. Use parse to keep an exact
value in Python.

## Graphical calculator • local and offline

The coverage run (`coverage run --branch --source=schanuel -m pytest -q`)
passed **392 tests** in 39.12 s with **92%** combined coverage. Twenty
HTTP and worker tests exercised packaged assets, exactness labels, bad
inputs, timeouts, origin checks and recovery. Ruff passed. Headless Chromium
passed `tests/browser_smoke.py` at 1280×840, 820×768, 390×844 and 320×720.
It exercised the keyboard, simulated touch input, decimal controls, the
clipboard, history, errors, help and full-value reuse of 1/3.

`schanuel --web` is opt-in and binds only to IPv4 loopback. There are no
external scripts or network services. A fresh local worker handles each
calculation, with a 15 s timeout and a 768 MiB address-space cap on Linux.
The UI allows up to 10,000 fractional places. Exceeding a resource budget
produces an error with no answer. These UI limits do not apply to Python.

## Reusable formulas and independent stress runs

The full suite passed **407 tests** in 19.36 s. The calculator accepts
named exact values in Python, floor/ceiling, round, min/max, hypot and
logarithms to a supplied base. Values are bound directly without string
interpolation. The two stress runs below had no mismatches or failed proofs.

| Seed | MPFR bit checks | Generated identity replays | Nonzero perturbations | Seconds |
| --- | ---: | ---: | ---: | ---: |
| 167354 | 160,000 | 240 | 22 | 17.249 |
| 12122026 | 240,000 | 360 | 33 | 17.768 |

The second run used `--samples 15000 --identities 360`. Each sample checks
two values, both binary formats and the four MPFR IEEE rounding directions.
Nearest-away is covered by exact rational midpoint tests in the main suite.

## Replayable JSON evidence

The full suite passed **429 tests** in 20.54 s. Ruff passed. The CLI now
exports a complete sign certificate and reads it back with --verify.
Tests verified a tower identity in a fresh process and replayed saved
certificates with LLL, Gröbner search and the tower search constructor
disabled. Altered coefficients, vectors, multipliers, duplicate keys,
bounds and a wrong conjugate were rejected. The checker shares graph
compilation and arithmetic libraries with proof search. This is an
executable check, without a claim of a formally verified or independently
implemented proof kernel.

## Large logarithm relations and composed enclosures

The full suite passed **435 tests** in 27.26 s. Ruff passed. Exact GCD
splitting and rational row reduction now propose products of logarithm
arguments without prime factorization. The number of independent relations
agreed with a separate prime-factor matrix on 30 generated sets. With LLL
disabled, log(2^500000) = 500000 log(2) replayed in a separate smoke run
in 0.40 s after warmup. A nonrational log example still exercises unbounded
integer enumeration. An additional independent directed MPFR oracle
enclosed 96 compositions of sqrt, sin, log, exp and division and checked
768 corresponding binary encodings.

## Compact decimal scales

The coverage run passed **457 tests** in 51.03 s with **93%** combined
line and branch coverage. The 22 decimal-scale tests also passed under a
900 MiB address-space cap. Scientific literals such as 1.25e-10000000000
are stored as a rational times a compact power. Scaling, cancellation,
ties, significant digits and both IEEE encodings were tested with positive
and negative exponents through 2^70. Symbolic expansion and full fixed-place
output can still require enormous memory for general expressions.

## Distribution and final verification

Both stress seeds passed again on the compact-scale implementation. The
first run took 11.203 s and the second took 16.665 s. Together they checked
400,000 MPFR encodings, 600 generated zero certificates and 55 nonzero
perturbations. No discrepancies were observed. The latest nine-batch warm
benchmark ran separately from the local tests. See benchmarks/results.json
for the full data and batch sizes.

| Operation | Median per call |
| --- | ---: |
| Parse a price, apply a tax rate and format two places | 0.113 ms |
| Compare π with 22/7 using intervals | 0.063 ms |
| Round π to binary64 | 0.027 ms |
| Print 10,000 fractional places of π | 3.953 ms |
| Prove log(2) + log(3) = log(6) | 8.574 ms |
| Replay that identity from JSON | 5.876 ms |
| Print 50 fractional places of the isolated quintic root | 0.299 ms |
| Separate an exact log identity perturbed by 2⁻¹⁰⁰⁰⁰ | 0.120 ms |
| Round the binary64 case perturbed at bit 4,096 | 0.726 ms |

These are observations on a shared x86-64 Linux machine with Python 3.12.3,
FLINT 3.6.0 and SymPy 1.14.0. Host load varies. These samples do not bound
worst-case proof time.

`python -m build --no-isolation` built a source archive and wheel. A fresh
virtual environment outside the repository installed the wheel and runtime
dependencies. Both pip checks passed. All five Python guide examples, the
recipes, all seven CLI demonstrations and JSON proof replay passed in that
environment. The installed graphical calculator passed the same four
Chromium viewports, including keyboard, simulated touch and clipboard use.
The environment used Linux. macOS, Windows and physical touch hardware
were not tested. The library has no external deployment or package release.

## ExactMath for Python • compatibility

The local distribution is now `exactmath` 0.2.0. Both Python import names
share the same types, functions and native context. Both module entry points
and terminal commands remain available. The brand, command and HTTP tests
passed **97 tests**. The old and new commands both answered Yes to
`1/3*3=1` in the editable installation. This project is distinct from
JavaScript's `exact-math`. There has been no public package release.

## Compile-time work checks • arithmetic and finite input grids

The first compiler suite passed **97 tests**, including all five rounding
modes, exact ties, invalid domains, guards checked before division, hostile
decimal exponents, 1,000 random rational comparisons against an independent
Fraction expression, every point on several small grids, certificate
tampering and replay with relation search disabled. Ruff passed. A review
caught an integer-valued transcendental exponent accidentally enabling the
negative-base branch. The compiler now preserves the eager power domain.

The example `price * (1 + tax)` with cent prices through 100,000 and rates
in ten-thousandths through 1 has 100,010,010,001 input pairs. The compiled
plan needs six plan instructions and at most 45-bit arithmetic. An integer
test of `exp(x) > 10` from −1,000,000 through 1,000,000 took 21 regions
and at most 22 instructions per call. These are structural bounds. They
exclude input decoding, initial compilation and certificate verification.
A plan fails to build if the analyzer cannot establish its contract within
the requested limits. The ordinary one-off calculator is unchanged.

## Reusable proofs across large grids

The two compiler test files passed **222 tests**. A bounded-denominator
argument now covers linear combinations of a single closed real coefficient
and exact rational formulas. Tests compare πr² across a grid specification
of 1,000,000,000,001 possible radii with exact scalar evaluations at
selected points in all five rounding modes and both IEEE formats. The
proof covers all inputs. Tests also check both sides of decimal ties
perturbed by 2⁻¹⁰⁰⁰, including negative multipliers, and adjacent rational
thresholds for denominators through 100. Monotone comparison now reduces
the earlier exp(x) > 10 example to four steps without any subdivision.
Unit circle and exp/log identities include domain checks on discarded
subexpressions.

## Python formulas at definition time

The tracing suite passed **73 tests**, with **316 tests** passing across
tracing, the Python API and both earlier compiler suites in 6.65 s. The
decorator accepts straight-line formulas, named guards and closed elementary
coefficients. Tests cover reflected comparisons with π, rejecting branches,
shared intermediates, replay, and preserving positional parameter order.
A separate domain audit exposed a mismatch for explicitly complex exponents
at zero. It is tracked in the following compiler audit.

## Domain and budget audit

All **313 compiler tests** passed in 4.91 s. Both compilation paths now
preserve the logarithmic domain of an explicitly complex exponent, including
zero imaginary parts. New tests exercise invalid bases in predicates,
direct outputs and nested operations. Partition budgets count stored
fractions, fixed-point results and IEEE widths. A fixed request for
`1e10000000000` fails within the default budget before expanding the
digits. The same constant rounds to positive infinity for binary64.

## Rounding within formulas and distance calculations

The **48 additional tests** for these paths passed in 1.69 s. They include
exact squared IEEE midpoints and their neighbors from zero to overflow,
both formats, every rounding mode, and thresholds of either sign. Random
decimal inputs agree with Python Fraction rounding at positive and negative
precisions. The compiler now handles intermediate round, floor and ceil,
binary square root and hypot, and comparisons of distances in bounded
integer arithmetic. A bill with two items of 1.005 totals 2.00 when each
line rounds to cents first and 2.01 when only the sum rounds.

## Shared coefficients and monotone decisions

The **385 compiler tests** passed in 14.40 s. A plan for πr² over cent
increments through 10¹⁰ now takes five instructions, with no table.
Multiple copies of a real coefficient can share the same rational cut.
Tests include unrelated coefficients, nonlinear products and invalid
divisions. Arctangent thresholds include both excluded endpoints.
Interval partitioning remains tested on atan(x) + 1 > 2.

## Build checks for applications

The command and compatibility suites passed **96 tests** in 4.75 s.
`exactmath compile` emits data-only JSON. `exactmath check` verifies the
saved evidence, reconstructs the plan and can require a stricter budget.
`exactmath run` verifies the file before evaluating named decimal inputs.
A five-step deployment budget rejected the six-step checkout formula.
Tests include cross-process replay of an identity, invalid requirements,
an altered file and a worker timeout that returned no result. The Python
API exposes the same independent budget check and the original grid size.

## Arithmetic costs, direct decimal inputs and application guide

All **517 compiler and command tests** in the targeted run passed in
11.25 s. Binary conversion now uses the range of reachable exponents.
An integer from −1,000 to 1,000 fits a 64-bit binary64 plan, and the
square root of an integer from zero through 1,000 fits a 128-bit plan.
Tests cover signed coefficients, both formats and all five modes near
binade, subnormal and overflow transitions. A 5,000-digit decimal input
and its saved plan round-trip without changing Python's integer limit.
A subsequent **141 tests** passed across the compiler and executable
guide, including zero allowed lookup regions at build time.

## Reproducible application workloads

The new seeded test generator builds arithmetic, absolute value, rounding,
min/max, powers and guarded-by-construction division expressions alongside a
separate implementation in Python Fraction. Seeds 271828 and 314159 each
replayed 1,008 plans and checked 100,000 rational results plus 40,000 IEEE
encodings. The IEEE oracle uses both directed 3,000-bit MPFR bounds for π,
exact rational scaling and offsets, and final MPFR rounding. Both endpoints
must agree. These runs exercise nearest-even and the three directed modes.
Exact boundary tests separately cover nearest-away.

Nine warm batches on this shared Linux host gave the following medians in
microseconds. The calculator column includes parsing each expression. The
compiled column includes input conversion and checks. See
`benchmarks/plan_results_0.2.0.json` for the formula, sample, bounds and batch
sizes. Repeated identical inputs can benefit from ordinary solver caches.

| Formula | Build | Verify | Compiled call | Calculator |
| --- | ---: | ---: | ---: | ---: |
| Checkout | 174.19 | 383.86 | 17.15 | 289.17 |
| Checked division | 202.96 | 368.12 | 7.97 | 142.66 |
| Distance predicate | 155.28 | 376.07 | 9.39 | 134.86 |
| Circle area | 572.75 | 819.61 | 6.11 | 177.09 |
| Arctangent identity at a decimal tie | 47,793.95 | 21,085.76 | 5.42 | 444.39 |
| Interval partition | 7,577.53 | 9,153.43 | 3.19 | 77.43 |

These measurements demonstrate the cost of rebuilding or replaying a plan
for each request. A long-running application should load and check it once.
Wall-clock measurements on a shared host vary and provide no deadline.

## ExactMath 0.2.0 • verification on Linux

The combined line and branch run passed **1,008 tests** in 76.77 seconds
and reported **94% coverage**. Ruff lint and format checks passed on all
59 Python files. The final 28 partition tests exhaust small grids across
zero, negative powers, signed underflow, two-variable exclusions and
separate depth and region limits. Coverage of the partition builder is 99%.

The following independent runs passed after the changes to decimal parsing,
integer rounding and IEEE shift bounds. Time varies on the shared machine.

| Program and seed | Results checked | Seconds |
| --- | --- | ---: |
| stress_plans.py 271828 | 1,008 replays, 100,000 Fraction results, 40,000 MPFR encodings | 12.754 |
| stress_plans.py 314159 | 1,008 replays, 100,000 Fraction results, 40,000 MPFR encodings | 13.778 |
| stress.py 167354 | 160,000 MPFR encodings, 240 zero proofs, 22 nonzero perturbations | 33.230 |
| stress.py 912187 | 240,000 MPFR encodings, 360 zero proofs, 33 nonzero perturbations | 40.489 |

To reproduce, run the following in the test environment.

```sh
python -m coverage run --branch --source=schanuel,exactmath -m pytest -q
python -m coverage report
python benchmarks/stress_plans.py --seed 271828 --formulas 1000 --samples 100 --ieee 5000
python benchmarks/stress_plans.py --seed 314159 --formulas 1000 --samples 100 --ieee 5000
python benchmarks/stress.py --seed 167354 --samples 10000 --identities 240
python benchmarks/stress.py --seed 912187 --samples 15000 --identities 360
python benchmarks/plans.py --repeats 9
```

Built the wheel and source distribution with `python -m build --no-isolation`.
Two fresh environments outside the checkout installed the wheel and source
archive independently. Both passed pip check, shared the new and original
Python types, ran the two example scripts and answered both command names.
The installed wheel also passed all eight Python guide examples, the terminal
demonstrations, calculator proof replay, saved-plan checks with a tighter
budget, and a cross-process arctangent proof replay with search disabled.
The installed local web calculator passed Chromium at 1280×840, 820×768,
390×844 and 320×720. These checks used Python 3.12.3, python-flint 0.9.0,
FLINT 3.6.0 and SymPy 1.14.0 on x86-64 Linux.

The project is local. No release was uploaded. General termination remains
conditional on complex Schanuel, and the implementation and proof checker
share code. Finite-grid analysis is conservative. Compiled calls have a
structural work bound, with no wall-clock or constant-time guarantee.

## 0.3 design and baseline

The new compiler work starts from local commit 0d49d54. An isolated
installation of the prior wheel imported successfully with python-flint
0.9.0 and SymPy 1.14.0. Its SHA-256 is
`a3741937d974de3ca0d034b867181124b4f1c44b2c59a8ad89aba4a732b6428b`.
The new graph, grouped results, checking and batch contracts are specified
in the design. No new implementation results are claimed at this point.

## Shared graph and grouped answers

The original compiler, tracing, rounding, cut, cover, command and guide
suite passed **549 tests** after the graph change. The additional **32
shared-plan tests** passed after tightening rounded numerator bounds and
skipping irrelevant partition axes. They include three historical artifacts
built by the isolated 0.2.0 wheel. A 60-level repeated difference, previously
rejected after exponential string growth, compiles to three instructions.
A four-result checkout with quantity and explicit line tax rounding uses
13 instructions including conversions. Both arithmetic and lookup outputs
can share an input contract. Multiple lookup depths and sizes are added.
The new source encoding is under development until the separate program
checker and release tests land.

## Batches and actionable rejections

All **610** targeted tests passed together in 16.87 seconds, including
the original scalar tests, graph transport, isolated old artifacts and
29 batch and diagnostic cases. Ruff passed. Tests distinguish a real
zero divisor from an interval analysis that cannot exclude zero, check
strict guards on integer grids, verify row numbers and stream consumption,
and share a batch plan across threads. The checkout now fits 50-bit
intermediates at its largest accepted inputs. The structural batch ceiling
is the row cap times the scalar ceiling, with shared proofs counted once.

## Independent arithmetic check

The **610** compiler and guide tests passed with checking enabled. The
additional **49** checker tests passed, including a standalone run using
Python with `-I -S`, changed instruction order, incorrect scales, unsafe
divisions, new checksums, narrowed budgets and invalid trees. A same-size
false lookup answer passed the structural check and failed full replay as
intended. The fresh stress run with seed 271828 replayed 1,008 plans and
passed 100,000 rational comparisons and 40,000 directed MPFR encodings.
The standalone checker has no project or third-party imports. It cannot
establish correspondence between source and instructions or stored answers.

## Specialized execution and CLI batches

The focused evaluator and CLI run passed **57 tests** in 5.64 seconds,
including 8,820 grouped row trials against the register interpreter,
signed divisors, excluded inputs, variable and common denominators,
every rounding mode and a 6,001-digit constant. The CLI accepts repeated
named outputs, shows individual instruction widths, checks aggregate
budgets and returns a complete JSON array or an error with a row number.
Seed 314159 passed 100,000 Fraction checks and 40,000 MPFR encodings after
switching to generated Python functions. No native compiler is required.

## Guard chains and discrete domains

Independent exhaustive testing found that conflicting constraints could
surface as an internal checker disagreement. The compiler now tests
order cycles and rechecks prior comparisons after tightening grid bounds.
It can certify division by end−start from start ≤ middle and middle < end,
in either guard order. Directly checked intermediate sums and products
are reused when grouping permits. A guard can establish a later use of an
already computed difference. An inconclusive domain proof can use a finite
cover, while a demonstrated invalid input still rejects the build.

The focused rerun passed **75 tests**. The generated guard program uses
separate Python Fraction expressions for every operation. Seed 119287
tested 12,000 contracts, replayed 2,318 accepted plans, checked 55,114
results, 58,468 exclusions and 5,348 failing inputs. It independently
confirmed 2,903 empty grids. Another 1,431 contracts were conservatively
rejected with no witness in arithmetic-only mode.

## Principal branches, diagnostics and arithmetic reports

An adversarial check found that simplifying sqrt(x+0i)² and exp(log(x+0i))
could label a valid negative x a domain error. The compiler now distinguishes
explicit complex operations from real ones and preserves the original
branch at each reachable point on a small grid. Closed real projections
and field operations on verified real-valued constants still use integer
arithmetic. Tests cover complex logarithms at zero, negative real roots,
complex exponents, cancellation of imaginary parts, and a singularity
inside a trigonometric identity. Failures inside larger expressions now
include a checked row when one is available.

The standalone checker also takes a consumer's own resource limits and
rejects guard registers as values, invalid fraction denominators and stored
NaN encodings. Detailed reports identify register reuse, rounding scales,
small constants and result names. **381 focused tests** passed. A repeat
of seed 564989 reproduced the same 8,000 guard outcomes. Seed 271828
again passed all 100,000 rational and 40,000 MPFR comparisons.

## ExactMath 0.3.0 • shared checkout and differential tests

The checkout specifies cents from 0 to 100,000 currency units, quantities
from 1 through 100 and rates from 0 to 1 in ten-thousandths. It covers
10,001,001,000,100 combinations without enumerating them. The plan rounds
the tax to cents before adding it. Its four outputs include a Boolean
shipping decision. A 100-row batch has a ceiling of 1,300 plan instructions,
50-bit mathematical integers and zero lookup regions. Input decoding,
iteration, allocation, building and verification are outside this count.

Warm medians in microseconds on x86-64 Linux with Python 3.12.3 follow.
Each version ran in a separate process. Each of the 11 repetitions checked
10,000 orders against an independent integer-cent and Fraction calculation.
Timing includes input conversion and production of all four answers.

| Implementation | Steps per order | Bits | Build | Verify | Per order |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.2.0, four plans | 25 | 64 | 494.022 | 929.443 | 23.985 |
| 0.3.0, four plans | 25 | 50 | 1896.978 | 2852.432 | 15.023 |
| 0.3.0, shared | 13 | 50 | 1062.260 | 1330.684 | 8.274 |

The shared calculation ran about 2.9 times as fast as four calls to the
previous wheel on this workload. The additional checks increased build
and verification time. The host is shared and no timing is guaranteed.
`benchmarks/checkout_results.json` stores individual samples and answer
digests. `benchmarks/plan_results.json` also records nine warm repetitions
of six scalar workloads, including the hidden arctangent identity at a tie.

Re-running the four stress commands from the 0.2.0 verification section
passed 2,016 plan replays, 200,000 comparisons against Fraction, 80,000
directed MPFR encoding checks, 400,000 general MPFR comparisons, 600
identity replays and 55 nonzero perturbations. The guard program checks
contracts by exhausting each two-dimensional grid with separate rational
functions. Totals below exclude duplicate reruns of the same seed.

| Guard seed | Contracts | Replayed | Accepted rows | Excluded rows | Failing inputs | Empty | Inconclusive |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 564989 | 8,000 | 1,514 | 36,015 | 38,171 | 3,611 | 1,932 | 943 |
| 314159 | 16,000 | 2,984 | 72,925 | 73,291 | 7,266 | 3,810 | 1,940 |
| 119287 | 12,000 | 2,318 | 55,114 | 58,468 | 5,348 | 2,903 | 1,431 |
| Total | 36,000 | 6,816 | 164,054 | 169,930 | 16,225 | 8,645 | 4,314 |

All reported failures reproduced and every claimed empty grid was empty.
The inconclusive builds ran with lookup regions disabled. These are
deliberately adversarial formulas and the proportions do not measure
application success rates.

```sh
python benchmarks/stress_guards.py --seed 564989 --trials 8000
python benchmarks/stress_guards.py --seed 314159 --trials 16000
python benchmarks/stress_guards.py --seed 119287 --trials 12000
python benchmarks/checkout.py --rows 10000 --repeats 11 --baseline-python /path/to/0.2.0/bin/python
```

The first full coverage run after branch handling passed **1,189 tests**
in 75.65 seconds with **95%** combined coverage. The grouped formula
display then gained a single list of named intermediates across results.
The focused command, tracing, graph and guide tests passed **138 tests**
including 200 named answers sharing a 51-node expression. The compact
display leaves the serialized program and its evidence unchanged.

## ExactMath 0.3.0 • installation and release checks

The final branch run passed **1,190 tests in 69.69 seconds** with **95%**
combined coverage. Ruff lint and formatting passed on all 68 Python files.
The separate arithmetic checker reached 97% and the specializer 98%.
These results used CPython 3.12.3, python-flint 0.9.0, FLINT 3.6.0 and
SymPy 1.14.0 on x86-64 Linux.

The wheel and source archive installed in two fresh virtual environments.
Both passed pip check. Tests ran outside the checkout in isolated Python
mode and checked the paths of the imported modules. Both installations
passed all 11 Python guide snippets, three application scripts, both import
and command names, seven terminal demonstrations, calculator certificate
transfer, grouped CLI builds, JSON batches on standard input, stricter limits
and row errors without partial output. The packaged arithmetic checker ran
with `-I -S` and rejected a 49-bit budget on the 50-bit receipt.

With relation search and new sign decisions disabled, each install verified
the two saved 0.2.0 application plans and three historical fixtures, then
ran a 100-order batch. The receipt was also verified and used in separate
command processes. The installed wheel's local calculator passed Chromium
at 1280×840, 820×768, 390×844 and 320×720. The standalone checkout overview
passed all three views and three order limits at 21 viewport sizes from
320 to 1440 pixels wide.

The suite shipped in the source archive passed all **1,190 tests** again
in 39.81 seconds without coverage instrumentation. It ran outside the
checkout in isolated mode against the installed distribution. A second
checkout benchmark ran concurrently with these tests, using the installed
0.3.0 wheel. Medians were 32.097 microseconds per order for 0.2.0, 22.779
for four separate 0.3.0 plans and 12.723 for the shared plan. The speedup
over 0.2.0 was 2.52× in this run. The answers, file sizes, step counts
and integer widths matched the first run. See
`benchmarks/checkout_wheel_results.json` for the second set of samples.

The distribution is local. No artifact was uploaded to a package registry.
The general identity search still depends on complex Schanuel for its
termination argument. An accepted plan requires no runtime proof search.
The separate arithmetic checker and full replay serve different purposes.
Only full replay rederives the source calculation and verifies mathematical
evidence. Neither establishes a formal theorem about the implementation or
authenticates an artifact. Large build and verification workloads still
need appropriate host resource limits.
