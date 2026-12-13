# Exact elementary reals

## Contract

A number is a closed, finite expression. Inputs are integers, exact rationals,
π, real roots of polynomials over earlier expressions, and selected
complex algebraic numbers over the rationals. Operations include field
arithmetic, real radicals, exp, positive log, circular and inverse circular
functions. Complex arithmetic uses pairs of reals, with explicit principal
branches. Every operation must either keep a defined expression, report a
domain error or propagate a resource failure. A failed search is never a
mathematical answer. The library targets arbitrary working precision subject
to machine resources. It gives no uniform time bound.

There are two independent ways to finish a comparison. An outward enclosure
strictly separating the difference from zero proves its sign. A polynomial
identity, with its hypotheses checked at the selected branches, proves zero.
We use the complex Schanuel statement only to establish that this search
terminates for every input in the fragment. No returned sign relies on a
numerical independence guess or on acceptance of a new manuscript.

## Stack and numerical invariants

Use Python for expression graphs, proof search, certificates and the public
API, with FLINT/Arb for native multiprecision arithmetic, root isolation,
factorization and lattice reduction. Use exact sparse polynomials for
elimination. Check enclosures with independent MPFR directed rounding.
The numerical backend uses a dyadic midpoint with an outward dyadic radius.
Each elementary operation encloses its image on the entire input interval.
Export both endpoints rounded outwards. Keep the binary exponent separate
when magnitude alone decides overflow or underflow.

* Evaluate each shared node once per precision. Increase precision until
  separation, an exact witness or the requested output accuracy is reached.
* A ball overlapping a pole or a cut may be inconclusive. Resolve domain
  conditions by exact decisions on smaller expressions. Replace exact zero
  radicands and inverse-function endpoints before taking singular derivatives.
* Serialize changes of the native precision context and restore on exceptions.
  Never pass through machine floating point when constructing a rational.
* An algebraic constant carries its irreducible primitive polynomial and a
  certified isolating box. Use resultants for arithmetic, square-free
  factorization and isolation for conjugate separation. Refine the source
  boxes and select the unique candidate overlapping the image. This proves
  the chosen root without rounding it to a nearby root.

## Real roots over earlier expressions

The coefficients of a polynomial can themselves be arbitrary defined real
expressions. Trim leading zeros by exact decisions and remove powers of the
indeterminate at zero. Divide by the leading coefficient, then use Euclidean
GCDs with the derivative and Yun's decomposition in characteristic zero.
A square-free factor F has simple roots in the actual coefficient field.
All divisions and sign queries here refer to the previous tower. There is
no circular appeal to the root being defined.

Start with endpoints outside 1 + max |c_j| for a monic factor, using an
outward binary order bound. Differences of Sturm variations count distinct
real roots. At a split, skip exact roots of F by trying successive interior
dyadics. A fixed factor has finitely many forbidden points, so subdivision
contracts uniformly for that factor. An interval containing just one root
has opposite nonzero endpoint signs. Save this bracket and the factor in
the new node. Roots from different factors are ordered by exact comparison.

For each requested precision, interval Newton encloses the selected root r
by the mean value theorem, r = m − F(m)/F′(ξ). The ball for ξ contains both
m and r. Only divide when the entire derivative enclosure excludes zero.
When contraction fails, sign bisection on the original bracket is safe.
Try the two quartiles as well as the midpoint. At most one can be the root.
For any fixed finite depth, sufficiently precise coefficient enclosures
eventually allow those splits. This proves convergence even at a dyadic root.
In the tower, substitute the new variable into F and clear denominators.
The derivative at r remains nonzero because the denominators are nonzero.
This gives precisely the simple-root hypothesis used below.

## A constructive Richardson-style tower decision

Lower the validated DAG in topological order to rational functions over
Q(i). Adjoin a variable for each algebraic root and for the unknown member
of each pair (z,w) with w = exp(z). For exp, z already belongs to the
previous field. For log, w does. Encode π by (iπ,−1), sin and cos by
exp(ix) and its inverse, and atan by (2i atan x,(1+ix)/(1−ix)).
Track numerical enclosures of the actual variables alongside this formal
calculation. All rational function denominators must be nonzero by construction.

At each stage keep an ideal J generated **only by proved equations**. For
an algebraic root insert its defining polynomial with denominators cleared.
For a new exponential pair look for integers a > 0,b₁,…,bₘ with

    a z + Σ bⱼ zⱼ = 0.

Two exact shortcuts propose dependencies. Row reduction over Q separates
the real and imaginary coefficients of formal polynomial exponents. For
logs of positive rationals, collect numerator and denominator factors and
split every pair that shares a nontrivial GCD. Each split strictly reduces
the product of the distinct factors. The resulting pairwise coprime
integers have disjoint prime supports, so rational linear relations among
their valuation vectors are exactly the multiplicative dependencies.
Prime factorization is unnecessary. The checker still verifies the actual
premise and branch of every proposed equation.

LLL on rounded real and imaginary coordinates can suggest short relations.
Dovetail it with exhaustive enumeration of primitive integer vectors of
increasing height. An enclosure test may reject a candidate. Accept one
only with the following exact evidence in the preceding tower.

* For exp, prove the displayed linear equation by polynomial arithmetic.
  Then insert the binomial wᵃ ∏ wⱼ^bⱼ = 1 after clearing negative powers.
* For log, prove wᵃ ∏ wⱼ^bⱼ = 1 by polynomial arithmetic. The displayed
  linear form is now in 2πi Z. A certified imaginary part strictly between
  −6 and 6 forces winding number zero. Insert the linear equation.
* An unresolved pair contributes no equation. A later pass can retry
  earlier proposals with more precision and more proved equations.

### Why polynomial membership must be local

Let P be the numerator to test, and p the kernel of evaluation at the
actual tuple. A defining polynomial need not stay irreducible over the
earlier field. Requiring membership in J alone can miss a true zero on
the selected branch. Search for a witness

    H P = Σ Aⱼ Gⱼ,     Gⱼ ∈ J,     H(actual tuple) ≠ 0.

Use exact Gröbner reduction with tracked coefficients and generators of
the ideal quotient J:P. Check the displayed identity coefficient by
coefficient. Certify H ≠ 0 by a real or imaginary interval excluding zero.
This also handles conjugates and unrelated presentations of the same root.
The simple case H = 1 is a useful fast path. For a missing witness,
refine and retry. No negative conclusion is drawn from a remainder.

### Termination argument, conditional on complex Schanuel

After all true dependencies on predecessors have been discovered, the
transcendence degree of each prefix is its rational exponent rank r.
Indeed a dependent pair adds at most an algebraic element, and an
independent pair adds at most one transcendental element. Schanuel applied
to a basis gives the reverse inequality, so the new member of each
independent pair is transcendental over the preceding field.

Inductively J localized at p equals p localized at p. Modulo the earlier
localized ideal the coefficient ring is the field of actual earlier
values. For a transcendental step there is no new kernel. At an algebraic
step the inserted polynomial has a simple root at the selected value.
Its derivative there is nonzero by separability, by a nonzero radicand or
exponential, or by the nonzero linear coefficient. Localizing inverts all
other factors, leaving the minimal polynomial. This proves the induction.
Thus every true polynomial zero admits the witness above. At least one
generator of J:P must evaluate nonzero if any element does. Its enclosure
eventually separates. This argument also proves, by induction on the
prefix, that every necessary dependence will eventually be certified.
Fair enumeration and refinement give termination for both outcomes.

This triangular argument replaces a general differential-algebra solver.
It needs no oracle for rational independence and no complexity bound for
linear forms in logarithms. General implicit equations, arbitrary programs,
unrestricted variable functions and constants such as Euler's gamma and
ζ(3) are outside this contract.

## Output proofs

Scale by exact radix powers. Refine until the enclosing endpoints round to
the same integer or until a single boundary remains. In the second case
compare exactly to that rational boundary, including even parity on ties.
Expose both fractional-place and significant-digit output. Use the same
principle on the binary lattice with precision 24 or 53, a fixed subnormal
step below the first normal, and a virtual next binade at overflow.
Return bits directly, without intermediate binary64 rounding. Mathematical
zero has positive sign. Preserve the sign of a nonzero input rounding to
zero. A negative zero
literal or imported negative floating-point zero carries a sign for display
and conversion. The sign does not affect equality or branch selection.
Support nearest-even, nearest-away and all three directed modes.

## Milestones and proof obligations

1. Check dyadic bounds, interval images, precision restoration and MPFR
   differentials for arithmetic, radicals, exp/log, sin/cos, atan and π.
2. Check algebraic root counts, multiplicities, conjugates, exact arithmetic,
   polynomial evaluation, independent root isolation and branch selection.
3. Check DAG domain semantics, witness replay and rejection, exhaustive
   fallback without LLL, nested exponentials, logs, roots, winding and trig.
4. Check rational ties in even and odd radices, hidden ties, adjacent floats,
   subnormals, carry, overflow and sign against exact or independent oracles.
5. Package the library, CLI and benchmark. Stress high precision, ill
   conditioning, deep sharing and malformed input. Record measured results
   and remaining limitations in STATUS.md at each milestone.

## References

* D. Richardson, “How to recognize zero”, Journal of Symbolic Computation
  24 (1997), 627–645. The local-ideal construction above specifies the
  variant implemented here.
* [Complex Schanuel statement and December 2026 manuscript](https://github.com/openai/math/tree/main/preprints/Schanuels-conjecture-December-11-2026).
  This project does not verify that manuscript.
* [FLINT real balls](https://flintlib.org/doc/arb.html),
  [complex root isolation](https://flintlib.org/doc/acb_poly.html) and
  [MPFR rounding semantics](https://www.mpfr.org/mpfr-current/mpfr.html).

## Certificate boundary

A version-one JSON sign certificate records the working precision, signed
dyadic endpoints, decision method and sign. A tower certificate additionally
records all accepted exponent dependencies in order and the final local
membership witness. Each polynomial is a list of monomials with Gaussian
rational coefficients. Unbounded integers are exact decimal strings.
Neither Python source nor pickled objects participate in the format.

The checker takes the original defined expression as a separate input.
It re-evaluates the graph, checks the reported endpoints, reconstructs the
field and verifies each lifted identity, invertibility at the selected
point, and the winding restriction where needed. It never needs to accept
an unsuccessful search as a claim. For an algebraic shortcut the checker
recomputes the selected algebraic value by factorization and isolation.
Rebuilding an input expression can itself require domain or root decisions.
These decisions are trusted inputs to sign replay. Exact endpoint matching
can reject certificates across versions of the numerical libraries.
A certificate proves the sign on replay. It provides no authentication or
guarantee of origin. Checking untrusted expressions or large integers may
require substantial resources and belongs in a resource-limited process.

## Compiling an application formula

The general solver decides a closed expression. A reusable formula needs a
different guarantee. Before deployment the caller specifies a finite grid
for each input, optional checked preconditions, an output representation and
a work budget. Compilation must either produce a total plan on the accepted
inputs or fail. There is no fallback to general proof search during a call.

* Interpret a decimal input as signed integer ticks over a fixed power of ten.
  Reject out-of-range values and extra precision without rounding. Bound the
  accepted literal size as well as the numerical value. The grid admits a
  finite proof while representing realistic prices, counts and measurements.
* Lower field arithmetic into straight-line operations on integer pairs
  (n,d) with d positive. Prove bounds N,D on |n| and d inductively. For
  addition use N₁D₂ + N₂D₁ and D₁D₂. For products use N₁N₂ and D₁D₂.
  Division requires a proof that the divisor is nonzero from interval bounds
  or a prior guard. Swapping its components and normalizing signs gives
  N₁D₂ and D₁N₂. This argument needs no cancellation or probabilistic
  assumptions. Lower fixed powers by squaring. Count the generated
  instructions and bound temporary integers, including comparison cross
  products, final scaling and rounding. Reject excessive work at build time.
* Guards are separate checked instructions. They execute before any operation
  relying on them. A failed guard is an input error. An operation used in
  checking a guard must itself be defined under the earlier guards.
* Fold closed subexpressions once. A nearby rational is only a proposal
  until equality is certified. When an elementary function cannot be lowered
  to bounded integer arithmetic, try covering the input grid with disjoint
  boxes. Return a constant on a box only after establishing every domain
  condition and a common answer by interval arithmetic. Bisect an unresolved
  box into exhaustive integer ranges. At a singleton, use the exact solver
  during compilation. Reject uncovered cases when the partition budget runs
  out. The caller can narrow the input specification or explicitly increase
  the build budget. Calls follow fixed integer comparisons to a stored answer.
* Persist the formula, contract, work bounds and mathematical evidence as
  data. On loading, rederive the plan and verify the saved signs without
  searching for relations. This is build or startup work. Neither compilation
  nor verification has the per-call bound. The bound counts operations in
  the plan and their integer widths. It excludes time spent scheduling,
  allocating memory and decoding a caller's input representation. There is
  no claim of constant-time execution or a wall-clock deadline.

### A single real coefficient on a finite grid

Consider a rational circuit computing a = n/d and b = m/e with d,e > 0.
The compiler can often express the requested result as a·c + b with a
closed real c, for example the area πr². For comparison against zero use
Q = 1. For rounding to p decimal places use Q = 2·10ᵖ. For binary32 or
binary64 use Q = 2¹⁵⁰ or 2¹⁰⁷⁵. Every decision boundary belongs to the
lattice k/Q, including directed rounding boundaries, midpoints, zero,
subnormals and overflow thresholds.

For n ≠ 0 the equality a·c + b = k/Q is equivalent to

    c = (k·e − Q·m)·d / (Q·e·n).

Every such rational in lowest terms has denominator at most
D = max(1, Q·E·N), using static bounds e ≤ E, |n| ≤ N. If n = 0 the
coefficient c is irrelevant. Choose a closed dyadic cell containing c of
width strictly less than 1/D² by an exact floor decision. Two distinct
fractions with denominators at most D differ by at least 1/D², by cross
multiplication. At most one can lie in this cell. If present, it is the
fraction nearest the cell center among denominators at most D. Find that
fraction by continued fractions. If it lies outside the cell, use the
center. Otherwise prove its order against c and choose the corresponding
endpoint, or use the fraction itself on equality. This rational preserves
**all** comparisons to these boundaries, even when n changes sign. It is
internal to this final rounding or predicate. Returning it as the value
of c or allowing later unconstrained arithmetic would be unsound.

Monotonicity also turns exp(x) compared to a positive constant into a
comparison of x against a single logarithm. For rational x, the denominator
bound of x suffices directly. Logarithm inversion requires positivity.
Other structural rewrites check the domain of every eliminated expression,
including the common argument of sin² + cos². A successful plan needs no
assumption about the eventual termination of a future proof search.

### Python formula tracing

The decorator invokes a trusted Python function once with symbolic parameters
in declaration order. Numeric literals become exact nodes in a graph.
Arithmetic, comparisons and optional requirements use the same graph and
compiler as text formulas. Captured elementary constants keep their original
grouping. A traced comparison cannot select a Python branch or serve as a
number. Compilation stores the graph, contract, program and evidence.
The original callable is unnecessary for evaluation or replay.

Only operations on the symbolic inputs participate in tracing. Python
itself runs constant expressions, control flow independent of the inputs,
and side effects at definition time. This is a contract for the returned
expression. It does not analyze arbitrary Python code. In particular,
identity tests and inspection of a symbolic object's type do not express
mathematical conditions. Use comparisons and the checked requirements.

### Domain preservation and stored results

The integer-power rewrite requires a closed exponent whose ordinary
evaluation produces a Real with an integer rational payload. An explicitly
complex exponent uses a principal logarithm even when its imaginary part
is zero. The rational circuit and the interval cover share this test.

An explicit complex intermediate can also change a root or logarithm's
domain, even when its imaginary part is zero. The graph records complex
operations and stops propagating this flag at closed real projections.
Field operations on closed complex constants may enter the real circuit
once zero imaginary part has been established. For input-dependent complex
branches the compiler instead evaluates the typed expression on individual
grid points after guard checks. It uses no real interval rewrite on those
branches. If too many points remain, the build fails on the region budget.
This conservative path handles formulas such as sqrt(x+0i)² at negative x.
An error on a nested constant is checked against the full formula at a
candidate point before the diagnostic labels that point a failure.

For a partition, the width includes the guarded input program, split
thresholds (bounded by input ticks), stored integer numerators and
denominators, or the full IEEE output width. Fixed strings count the
absolute scaled integer and the decimal scale, so padding cannot hide
an unbounded output. Lookup returns an immutable answer. The compiler
checks the order of a fixed result before expanding a huge exponent and
may conservatively refuse an excessively wide initial enclosure.

### Exact quantization inside a formula

For rational inputs, round, floor and ceil are monotone, so their interval
bounds follow from the endpoints. A positive decimal precision p scales the
numerator by S = 10ᵖ, rounds the quotient and returns the pair (k,S).
A negative precision scales the denominator by S = 10⁻ᵖ and returns (kS,1).
The latter numerator has magnitude at most S·ceil(N/S). The compiler
bounds the denominator and the doubled remainder before the operation.
Intermediate round uses ties to even, independently of the requested
final rounding mode.

For a nonnegative p/d, k = isqrt(floor(p/d)) is the floor of its square
root. Compare 4p against (2k+1)²d for the midpoint, applying parity on a
tie. The latter integer is at most 6p + 3d by 2√(pd) ≤ p + d. Decimal
rounding scales p by the square of the decimal scale. For IEEE rounding,
halve the floor binary order of p/d with downward integer division, clamp
the result to the minimum normal exponent, and scale by the square of the
inverse quantum for that binade. A carry advances the encoding, including
at the subnormal and overflow transitions. A distance comparison checks
the sign of its threshold before squaring. Comparing a square root with
a negative threshold by squaring alone would reverse some answers.

The coefficient rule also collects multiple occurrences of the same
interned real node across sums and differences. It preserves every
division check and skips absent offsets. Distinct coefficients and products
of two dependent factors require another proof strategy. For arctangent
comparisons, check the open range (−π/2, π/2) before taking a tangent.
An endpoint or exterior threshold gives a constant ordering only after
proving that the argument is defined.

### Build and deployment checks

A saved plan records the builder's limits. A consuming application can
impose its own limits on the recomputed bounds with check_budget. Zero
allowed regions at deployment requires an arithmetic plan. This check
does not authenticate the formula, its input ranges or the sender.

The compile, check and run commands accept an optional timeout. They
then perform the mathematical operation in a child process, returning
its output only after successful exit. Expiration discards all partial
output. Starting a process, reading the source file and writing the
result incur host overhead. A timeout is a cancellation mechanism for
build or verification work, independent of the structural per-call proof.
It supplies neither memory isolation nor a real-time execution guarantee.

### Reachable IEEE exponents

A nonzero integer pair (n,d) with |n| ≤ N and 1 ≤ d ≤ D lies in
[1/D, N] in magnitude. Its binary order is between −ceil(log₂ D) and
floor(log₂ N). A square root halves each order with downward integer
division. Clamp to the representable exponent range to bound the largest
left shift of the numerator and denominator separately. Exact zero has a
dedicated path. Account for the full output width in either case.

For the single-coefficient rule with b absent, |a·c| ≥ |c|/D when a and
c are nonzero. Use a strict sign enclosure of c to bound its binary order
from below, then subtract ceil(log₂ D). Clamp this lower exponent L to the
normal exponent range. For a format with f fraction bits, use a boundary
denominator 2^max(0, f+1−L). At a normal lower bound this includes every
halfway point above 2^L and also ±2^L themselves, so the replacement cannot
cross into a finer binade. At the minimum normal exponent the lattice
includes all subnormal midpoints. Zero remains a boundary. With an offset
or an inconclusive sign, use the full subnormal lattice.

For fixed-point output, rounding performs divmod directly on unreduced
integers with positive denominator. Common factors do not affect the
quotient or the comparison of twice the remainder with the denominator.
Plain decimal strings are decoded by shifting their exact digits. Long
digit strings use GMP without changing the host interpreter's safety limit.

## Application compiler 0.3

The compiler targets one common job. A developer writes a calculation
once, checks it on an entire class of inputs, then uses it on an invoice
or a batch of invoices. No tracing, planning or proof search is permitted
inside that call.

* **Source graph.** Intern each operation by its opcode, exact literal and
  ordered children. Trace Python directly into the same terms as the
  calculator parser. Number nodes after their children for transport.
  Validate names, literals, arity, backward edges and predicate placement
  on import. Preserve output order and guard order. A graph can have one
  anonymous output or a nonempty ordered set of named outputs. Decimal or
  IEEE settings apply to numeric results. Predicates stay Boolean.
* **Sharing.** Compile guards first and share rational registers across
  outputs. Fold only identities valid on the proved domain. Retain checks
  even when their values have no remaining users. Never publish a
  coefficient representative as the value of its source term. Each
  nonarithmetic output can have its own lookup tree. Sum all tree depths
  and conversions with the shared straight-line cost. Sum leaf counts and
  take the maximum integer width. A bound can overestimate the work if
  deepest leaves cannot be reached together.
* **Failure reports.** Give the failing operation or output, a reason and
  a remedy. An actual failing input must be on the declared grid, pass
  earlier requirements and fail the stated domain condition exactly.
  Absence of a proof or exhaustion of a budget is not a counterexample.
* **Execution.** Offer bounded batch calls. For a cap of R rows and S
  instructions per row, charge at most R·S arithmetic instructions at
  unchanged width. Count stored regions once. Reject surplus rows and
  identify invalid rows without returning a partial list. Iterator work,
  input decoding, memory allocation and wall time remain external.
* **Checking.** Carry explicit register instructions, typed output
  conversions and lookup trees as data. A separate standard-library
  checker must establish well-formed use of registers, positivity of
  denominators, guard order, admissible root operands and resource ceilings
  without importing the compiler, interpreter or real solver. Rebuilding
  from source and replaying mathematical evidence is still required to
  check correspondence with the intended formula and the stored answers.
  Keep the previous scalar artifact reader. No artifact supplies Python code.

The design draws on [CVXPY](https://www.cvxpy.org/tutorial/dcp/index.html)
for actionable rules, [JAX](https://docs.jax.dev/en/latest/automatic-vectorization.html)
for tracing and batching, [Numba](https://numba.readthedocs.io/en/stable/user/jit.html)
for function specialization, [XLA](https://openxla.org/xla/architecture)
for shared computations and [Fiat Cryptography](https://github.com/mit-plv/fiat-crypto)
for the goal of checking generated arithmetic. The implementation uses Python
integers and the existing exact solver. The separate executable checker is
an engineering cross-check. It supplies no machine-checked theorem.

Acceptance tests include old artifact replay, adversarial mutation with new
checksums, exponential source expansion, shared guarded outputs, repeated
ties and signed underflow, mixed arithmetic and lookup results, and a
comparison against the installed 0.2.0 wheel on identical rows. Compilation,
verification and execution are measured separately.

### Input diagnostics and batches

After each checked comparison the compiler can intersect operand ranges.
For a register with known denominator s and a strict lower bound b, use
(floor(s·b)+1)/s. For a strict upper bound use (ceil(s·b)−1)/s. Inclusive
bounds use ceil and floor, respectively. These are value refinements
only. Earlier instruction widths remain charged. A fixed-scale addition
or subtraction can keep that common denominator and add the numerators
directly. The maximum numerator after rounding n/d to scale S is
ceil(N·S/d) for fixed d. The larger intermediate N·S still counts.

A failed domain proof can trigger at most 128 attempts at finding an
example. Each candidate is an exact tick tuple evaluated through the
existing program prefix, including its earlier guards. Only an actual
violation qualifies. Budget failures and inconclusive intervals carry
no example. A successful analysis returns the already built plan.

A prepared batch checks its resource contract once. Iteration stops on
the first failure. Detecting excess rows in a stream consumes at most
one row beyond the cap and does no arithmetic on it. No partial result
escapes. Side effects of producing a row are outside this guarantee.

### Two complementary checks

A v2 artifact carries explicit integer instructions and typed result
conversions. Operands use canonical hexadecimal strings so a 5,000-digit
constant remains portable under Python's decimal digit limit. A tree is
either a singleton list containing an answer or an axis, cut and two
subtrees. A null leaf represents exclusion by the input checks.

The standalone checker imports only the standard library. It parses input
ticks separately, reads registers in order, derives its own interval and
unreduced integer bounds, checks common denominators, and learns restrictions
only after the corresponding guards. It uses Fraction rounding for
intermediate ties. For every tree it verifies the tick splits recursively,
checks output encodings and sums worst-case costs. The compiler must pass
this check before returning a plan. A conservative declared ceiling can
exceed the cost of the live instructions after unused work is removed.

This establishes structural safety of the supplied arithmetic under its
actual guard instructions. It cannot tell whether a guard implements the
intended formula, a stored answer is true, or a coefficient represents the
right cut. Plan.from_json reconstructs all of these from the supplied
source and replays the recorded decisions. It compares the entire
canonical record, including the regenerated program and output settings.
A caller must still choose the right source and trust the implementations
and the origin of the artifact. Neither check is a formal proof of the
Python or native library code.

### Executing a verified program

The specializer builds one straight-line Python function from checked
register numbers and a fixed table of operator templates. It puts large
integer constants, labels, output names and conversion functions in a
private namespace as data. Only the code object for the constructed
function is used. No module body or user-supplied text is executed at
load time. The interpreter remains the reference for compiler probes,
singleton checks and differential tests. This removes opcode dispatch
from the request path. It uses arbitrary-precision Python integers and
the same final exact rounding functions as the interpreter.

This is a trusted code generator. The separate checker establishes
properties of its input instructions. Equivalence between generated code
and the interpreter is tested, without a formal derivation.

### Ordered requirements

A successful comparison a ≥ b adds a directed edge from a to b. A strict
comparison marks its edge strict. Equality adds both weak edges. A path
with at least one strict edge is strict. The compiler maintains the
transitive closure incrementally. The checker instead follows the original
edges when an instruction needs a sign. Both can use the sign of a
difference computed before a guard for later operations, without moving
the guard or using it to justify earlier arithmetic. A cycle containing
unequal endpoints or an incompatible grid intersection rejects an empty
contract. The analysis does not decide every possible empty contract.

For exact rational arithmetic the compiler can reuse a checked sum b+c
in (a+b)+c. The same applies to products. The reuse table contains only
terms with established rational values. A failed interval domain proof
without a concrete failure can proceed to a finite cover if regions are
allowed. In particular x²−2 can straddle zero on an integer interval even
though no integer is a root. All reachable leaves must still be proved.
