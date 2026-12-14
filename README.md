# ExactMath for Python

A calculator and Python library that keep the full value of a calculation
until you choose how to display it. Decimal input is exact. You can ask for
two decimal places, thousands of digits, or a yes/no answer about two
numbers that look identical on screen.

```text
0.1 + 0.2 = 0.3               Yes
15% of 86.40                  12.96
√(3² + 4²)                    5
1/3 > 0.33333333333333333333  Yes
```

The Python import and terminal command are both `exactmath`. The original
`schanuel` imports and command still work. This project is separate from
the JavaScript package `exact-math`.

For a one-off calculation, use `calc`. For an application, describe the
inputs once. ExactMath can then check the formula before the first call.

```python
import exactmath as em


@em.function(
    price=em.Input(0, 100_000, places=2),
    tax=em.Input(0, 1, places=4),
    places=2,
    max_steps=8,
    max_bits=64,
)
def total(price, tax):
    return price * (1 + tax)


assert total("19.99", "0.075") == "21.49"
assert total.grid_size == 100_010_010_001
print(total.explain())
```

This accepts a price in cents and a tax rate in ten-thousandths. The
example covers more than 100 billion combinations with six instructions
and integers up to 45 bits wide. Compilation fails if the formula cannot
meet the requested limits. [See how to check a formula](#check-a-formula-before-deployment).

## Start here

Use Python 3.11 or newer on a platform with a `python-flint` wheel.
If you already have a checkout, start at the virtual environment step.

```sh
git clone https://github.com/krandder/exactmath.git
cd exactmath
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
exactmath --web
```

Open the local address printed in the terminal on the same computer.
Type a calculation and press Enter. Choose the number of decimal places
under the display. **Exact** means the digits shown equal the original
value. **Rounded** means the display changed the value. The **Ans** key
reuses the full calculation. Try showing `1 ÷ 3` to two places, then press
`× 3 =`. The answer is `1.00`.

The calculator runs locally with no external scripts or services. History
lives in the open page. Ctrl+C in the terminal stops the server. On Windows,
activate the environment with `.venv\Scripts\Activate.ps1` in PowerShell.

### Prefer a terminal?

Run `exactmath` to start a prompt. Type `help`, `places 2`, `auto` or `quit`.
Use `ans` in the next line to reuse the last exact number. You can also
pass a quoted expression or pipe one calculation per line.

```sh
exactmath '19.99 × (1 + 7.5%)' --places 2
exactmath 'sin(30°) = 1/2'
exactmath 'pi' --places 100
exactmath 'exp(pi*sqrt(163))' --compare 262537412640768744
exactmath 'pi' --f32
exactmath --demo
```

| To write | Type |
| --- | --- |
| Multiplication and division | `2 × 3`, `2*3`, `2π`, `2(3+4)`, `7/8` or `7 ÷ 8` |
| Powers and roots | `2^10`, `2**10`, `2¹⁰`, `√9`, `sqrt(9)` or `root(27, 3)` |
| Percentages | `15% of 80` means `0.15 × 80`. For a 15% increase use `80 × (1 + 15%)`. |
| Angles | `sin(30°)` uses degrees. `sin(pi/6)` uses radians. |
| Logarithms | `ln(x)` and `log(x)` are natural logs. `log(8, 2)` is base two. |
| Common functions | `abs`, `min`, `max`, `floor`, `ceil`, `round` and `hypot` |
| A comparison | `=`, `!=`, `<`, `<=`, `>` or `>=`. Use one comparison per line. |

Parentheses control grouping. Powers associate to the right. Implicit
multiplication has the same priority as `*` and `/`, so `2/3π` means
`(2/3) × π`. Use `2/(3π)` for the other grouping. Decimal rounding uses
nearest with ties to even unless you choose another mode.

## Check a formula before deployment

A **plan** is a callable formula with checked input ranges, output rounding
and work limits. Use the Python decorator above or write the formula as
calculator text. Both build the same kind of plan.

```python
import exactmath as em

share = em.compile(
    "bill / people",
    bill=em.Input(0, 1000, places=2),
    people=em.Input(0, 12),
    require="people > 0",
    places=2,
)
assert share(bill="10.00", people=3) == "3.33"

try:
    share(10, 0)
except em.InputError as error:
    print(error)  # Inputs must satisfy people > 0.
```

Without the requirement, zero people would be allowed and compilation
would raise `CompileError`. A requirement is checked on every call, before
the division. If you never want to accept zero, `people=em.Input(1, 12)`
is simpler. Multiple requirements run in order. A check may rely on earlier
checks. The decorator also accepts `require=lambda people: people > 0`.

### Return several answers and check a whole batch

This example calculates tax on the subtotal, rounds the tax to cents and
then adds it to the bill. Free shipping depends on the subtotal before
tax. The four results share one calculation.

```python
import exactmath as em


@em.function(
    price=em.Input(0, 100_000, places=2),
    quantity=em.Input(1, 100),
    tax=em.Input(0, 1, places=4),
    places=2,
    max_steps=13,
    max_bits=50,
    max_cases=0,
)
def receipt(price, quantity, tax):
    subtotal = price * quantity
    charge = round(subtotal * tax, 2)
    return {
        "subtotal": subtotal,
        "tax": charge,
        "total": subtotal + charge,
        "free_shipping": subtotal >= 50,
    }


assert receipt("19.99", 3, "0.075") == {
    "subtotal": "59.97",
    "tax": "4.50",
    "total": "64.47",
    "free_shipping": True,
}

# Reject the build if the bound for 100 orders exceeds this budget.
orders = receipt.for_batch(100, max_steps=1_300, max_bits=50)
bills = orders([("19.99", 3, "0.075"), ("1.00", 1, "0.005")])
assert [bill["total"] for bill in bills] == ["64.47", "1.00"]
```

For a single list, `receipt.batch(rows)` works directly. Each row can be
a tuple, a list or a dictionary of named inputs. A plan with one input also
accepts individual values as rows. For an iterator, supply `max_rows` or
use a prepared batch as above. A failure raises `InputError` with a
one-based `error.row` and returns no partial list. Checking for overflow
can read one extra row from an iterator. An iterator's own work and side
effects are outside the guarantee.

Text formulas also accept a dictionary of output names and formulas.
Numeric fields use the same output settings. Comparisons remain Boolean.
The cost includes every final result. The batch stores lookup regions
and proofs once. See [the complete checkout example](examples/checkout.py)
for a build script and a separate startup check. Run it with
`python examples/checkout.py` to see the 13 instructions, the half-cent
rounding cases and the error for a bad order.

### Understand a refusal

`analyze` runs the same checks as `compile` and gives you a report. A
successful report contains the callable plan, so you only build once.

```python
import exactmath as em

people = em.Input(0, 12)
report = em.analyze("100 / people", people=people, places=2)
assert not report.ok
assert report.issue.code == "domain"
assert report.issue.example == {"people": "0"}
print(report.explain())

fixed = em.analyze("100 / people", people=people, require="people > 0", places=2)
assert fixed.ok and fixed.plan(3) == "33.33"
```

A `domain` issue includes a checked failing input. `unproved` means the
compiler could not prove safety under the selected rules. For example,
an interval for `x² - 2` can include zero even when x must be an integer.
A small grid can be checked exhaustively if lookup regions are allowed.
`empty` signals contradictory requirements. A `budget` issue identifies
the limit in `issue.setting` and gives the bound in `issue.needed` when
known. Failed builds also expose the issue as `CompileError.diagnostic`.
For a named result, `issue.output` identifies the affected field when available.

### Choose inputs and outputs

- `Input(low, high)` includes both ends and accepts integers. Add
  `places=2` for multiples of 0.01. A plan accepts plain decimal text,
  integers, finite `Decimal` and `Fraction` values exactly on the grid.
  It rejects binary floats, excess precision and out-of-range values.
  Use `"0.1"` for one tenth. Strings use a decimal point without spaces
  or exponents. Very long redundant encodings can be rejected.
- A comparison returns a Boolean. An arithmetic formula returns an exact
  `Fraction` when that can be established. For a rounded answer, choose
  `places=n` for a fixed decimal string or `binary="f32"` or `"f64"` for
  IEEE bits as an integer. The default rounds to nearest with ties to even.
  Use `mode=em.Rounding.TOWARD_POSITIVE`, for example, to round upwards.
- Final rounding happens once. Use `round(x, 2)` inside a formula to round
  a line item to cents before summing. This operation uses ties to even
  independently of the final mode. Compiled formulas treat exact zero as
  positive. Negative nonzero numbers that round to zero retain a minus sign.
- Use ordinary Python arithmetic, `abs`, `round`, ExactMath functions such
  as `em.sqrt`, and comparisons as output fields in a decorated function. Its body
  runs **once at definition time** with symbolic inputs. Python evaluates
  constants and side effects then. Avoid input-dependent branches, identity
  tests such as `x is None`, and inspecting the type of a symbolic value.
  The guarantee covers the returned formula. Use `require` for input checks.
  Names must be lowercase and cannot be calculator functions or constants.
  Use `inputs={"places": em.Input(0, 9)}` for a name that overlaps an option.

### Know what the budget means

```python
from exactmath import Input, Plan, compile

area = compile("pi * radius²", radius=Input(0, 10**10, places=2), places=2)
assert area(7) == "153.94"
assert area.bounds.max_steps == 5

# Build once, keep the JSON with the application and verify it at startup.
saved = area.to_json()
verified = Plan.from_json(saved)
verified.check_budget(max_steps=5, max_bits=300, max_cases=0)
assert verified("0.50") == "0.79"
```

| Option | Default | What it limits |
| --- | ---: | --- |
| `max_steps` | 256 | Instructions on the longest call path, including guards and final output |
| `max_bits` | 4,096 | Width of mathematical integers in plan arithmetic, rounding and stored answers |
| `max_cases` | 256 | Regions if a formula needs a lookup tree |

An instruction can be a division, an integer square root or an output
conversion. These limits describe bounded work, with no promise of a
specific time in milliseconds. Input decoding, memory allocation, Python
overhead, building the plan and checking a saved plan are outside the
instruction count. Reuse the verified object across calls.

Rational arithmetic, integer powers, line rounding, distances, and many
comparisons compile to integer operations. A closed coefficient such as π
can often be eliminated for a particular comparison or rounded output.
The compiler can also prove that a whole region has one answer. It splits
unresolved regions or solves individual grid points during the build.
Every accepted input is covered. Calls never start a symbolic search.
`plan.grid_size` counts the input combinations before requirements.
Set `max_cases=0` during compilation or call `plan.check_budget(max_cases=0)`
to accept only arithmetic plans.

Input requirements use real rational arithmetic. If an output uses a
complex logarithm or root on variable inputs, the compiler can check
the original expression at each allowed point on a small grid. The final
answer must be real. For example, `sqrt(x+complex(0,0))^2` is defined at
negative x, while the real formula `sqrt(x)^2` requires x ≥ 0.

If the proof fails, narrow the ranges, add a valid requirement, or raise
the appropriate limit. For example, rounding `sin(x)` on a huge grid may
require too many regions. Rejection can mean the analysis is conservative.
There is no silent approximation or fallback to the general solver.

### Use a build script

Each `--input` takes a name, minimum, maximum and decimal places. Set the
last number to zero for integers. A nonzero exit status signals failure.

```sh
exactmath compile 'price * (1 + tax)' --input price 0 100000 2 \
  --input tax 0 1 4 --places 2 --timeout 30 > checkout.json
exactmath check checkout.json --max-steps 8 --max-bits 64 --timeout 30
exactmath run checkout.json price=19.99 tax=0.075
```

The last command prints `21.49`. It checks the saved plan each time.
For a server, call `Plan.from_json` once at startup. Loading rebuilds the
plan and verifies recorded signs without searching for new relations.
Check the formula, ranges and requirements against what you intended to
deploy. The checksum detects accidental changes and provides no sender
authentication. Pin dependency versions for repeatable evidence replay.

The optional CLI timeout stops a child process and discards incomplete
results. It applies to the computation, including verification when
loading a plan. File handling and process startup can add time. Use an
external memory limit for unfamiliar formulas. See the
[executable application examples](examples/compiled.py).

### Inspect the generated work

```python
import exactmath as em

plan = em.compile(
    {"share": "bill / people", "under_limit": "bill / people <= 5"},
    bill=em.Input(0, 100, places=2),
    people=em.Input(0, 10),
    require="people > 0",
    places=2,
)
print(plan.explain(details=True))
saved = plan.to_json()
audit = em.audit_budget(saved, max_steps=10, max_bits=20, max_cases=0)
assert audit.max_steps == 10
loaded = em.Plan.from_json(saved)
assert loaded(10, 3) == {"share": "3.33", "under_limit": True}
```

Every new plan passes a separate arithmetic checker before it becomes
callable. It derives bounds for the generated integer operations, checks
that guards precede dependent divisions and validates the sizes and
shapes of lookup tables. The optional `audit_budget` check does only this
part. It can run independently with standard Python on a version 2 plan.

```sh
python -I -S src/schanuel/_audit.py checkout.json --max-steps 8 --max-bits 64
```

Use **`Plan.from_json` or `exactmath check` for full verification**. A wrong
stored answer might fit in exactly the same number of bits as the right
one. Full verification also reconstructs the calculation, checks the
mathematical evidence and compares every instruction and stored answer.
The loader still accepts version 1 scalar artifacts from 0.2.0.

Named outputs and batches work in the terminal too.

```sh
exactmath compile --output 'share=bill/people' --output 'under_limit=bill/people<=5' \
  --input bill 0 100 2 --input people 0 10 0 --require 'people>0' --places 2 > split.json
exactmath check split.json --details --max-rows 20 --max-steps 200
echo '[[10,3],[20,2]]' | exactmath run split.json --batch - --max-rows 20
```

A batch is a JSON array. The command preserves exact decimal and fraction
results as strings, IEEE bits as hexadecimal strings and Booleans as JSON
Booleans. A failure reports the row and emits no partial answer.

## Python in three levels

**Get a display or a yes/no answer** with `calc`. Use named values to reuse
a formula. Strings supplied as values must be numeric literals.

```python
from exactmath import calc

assert calc("0.1 + 0.2") == "0.3"
assert calc("sin(30°) = 1/2") is True
assert calc("price * (1 + tax)", price="19.99", tax="0.075", places=2) == "21.49"
```

**Keep an exact value** with `parse` or `Real`. A displayed string is for
reading. Reusing the exact number avoids accumulating rounding error.

```python
from decimal import Decimal
from exactmath import Real, parse, pi, sqrt

third = parse("1 / 3")
assert f"{third:.2f}" == "0.33"
assert third * 3 == 1
assert sqrt(2) ** 2 == 2
assert Real(Decimal("2.675")).to_fixed(2) == "2.68"
area = parse("pi * radius²", radius="2.5")
assert area == pi * Real("6.25")
assert f"{area:.3f}" == "19.635"
```

Integers, `Fraction`, finite `Decimal` and numeric strings are exact.
In ordinary Python, `1/3` and `0.1` are already binary floats. Write
`Real(1)/3` or `Real("0.1")` instead. To preserve the precise binary value of
a measured float use `Real.from_float(x)`. Nonfinite input is rejected.

**Choose a numerical contract** when writing software. The same number
supports certified enclosures, exact order, fixed places, significant
digits and direct conversion to IEEE binary formats.

```python
from exactmath import Ordering, Rounding, log, pi

assert pi.cmp(3) is Ordering.Greater
assert pi.to_fixed(16, radix=16) == "3.243f6a8885a308d3"
assert pi.to_scientific(12) == "3.14159265359e+0"
assert pi.to_f32_bits() == 0x40490FDB
assert pi.to_f64_bits() == 0x400921FB54442D18
assert pi.shortest_f32() == "3.1415927"
assert pi.to_f64(Rounding.TOWARD_NEGATIVE) <= pi.to_f64(Rounding.TOWARD_POSITIVE)

difference = log(2) + log(3) - log(6)
assert difference.try_sign(max_bits=256) is None
assert difference.sign() == 0
```

`try_sign` and `try_cmp` use only interval evaluation and return `None`
when the specified working precision is inconclusive. Check explicitly for
`None` because `Ordering.Equal` is numerically zero. The precision budget
does not cap time spent building the expression, checking domains or in
native root isolation. The regular `sign`, `cmp` and comparison operators
also search for exact zero proofs.

| Operation | Guarantee |
| --- | --- |
| `x.enclose(bits)` | A closed dyadic interval at the requested working precision, increasing it if needed to resolve partial operations |
| `x.ball(bits)` | Width at most 2⁻ᵇⁱᵗˢ × max(1, abs(x)). Use `.lo` and `.hi` for rational endpoints or `.lower` and `.upper` for compact dyadics. |
| `x.to_fixed(n, radix, mode)` | Exactly n fractional places in base 2 through 36 |
| `x.to_scientific(n, radix, mode)` | n significant digits. Nondecimal output uses `@` followed by a decimal exponent. |
| `exact_rational(Fraction(1, 6))` | The exact recurring decimal `0.1(6)` |
| `x.to_f32_bits(mode)` and `x.to_f64_bits(mode)` | Direct encoding, including ties, subnormals and overflow |
| `x.to_f32(mode)` and `x.to_f64(mode)` | A Python float holding the rounded value. Binary32 is widened exactly after rounding. |
| `x.shortest_f32()` and `x.shortest_f64()` | Fewest significant decimal digits for nearest-even round-trip of the selected floating-point value |

The five `Rounding` modes are `NEAREST_EVEN`, `NEAREST_AWAY`,
`TOWARD_ZERO`, `TOWARD_POSITIVE` and `TOWARD_NEGATIVE`. Use the matching
lowercase hyphenated name with `--mode`. A negative nonzero that underflows
to zero keeps its sign. Mathematical zero normally outputs +0. A negative
zero literal, unary minus on zero or an imported −0.0 can carry a minus
sign for display and conversion. Exact real arithmetic does not emulate a
sequence of floating-point operations or IEEE status flags.

### Polynomial roots and complex numbers

```python
from exactmath import Complex, exp, i, log, pi, real_roots

((r, multiplicity),) = real_roots([-pi, -1, 0, 0, 0, 1])
assert multiplicity == 1 and r**5 == r + pi
assert r.to_fixed(8) == "1.35048396"
assert exp(i * pi) == -1
assert log(Complex(-1)) == i * pi
```

Coefficients run from the constant term upwards. `real_roots` returns
distinct roots in rising order with multiplicities. Coefficients may be
earlier exact real expressions. `alg(0, -pi, -1, 0, 0, 0, 1)` selects the
first real root in the calculator. `Algebraic.roots` includes complex roots
of integer polynomials. Complex logarithms use principal argument in
(−π, π]. Real logarithms require a positive argument. Choose `Complex`
explicitly to leave the real domain.

### Save and check evidence

```python
from exactmath import Decision, log

x = log(2) + log(3) - log(6)
evidence = x.decide().to_json()
assert Decision.from_json(x, evidence).sign == 0
```

```sh
exactmath 'log(2)+log(3) = log(6)' --certificate > proof.json
exactmath 'log(2)+log(3) = log(6)' --verify proof.json
```

The checker recomputes the interval and checks every supplied polynomial
identity and branch condition. A comparison certificate proves the sign of
the difference. The expression is provided separately. Use `--proof` for
a summary and `--json` for machine-readable results. Certificates are
versioned and may depend on the numerical library version. Treat a large
or untrusted certificate like a computational workload.

## Where the guarantees end

Values are finite expressions built from rationals, algebraic roots,
field operations, π, exponential and logarithmic functions, trigonometry,
inverse trigonometry and their implemented combinations. A variable in a one-off calculation
must already have a value. Compiled inputs have finite decimal grids. Arbitrary user functions, implicit transcendental
equations, Euler’s constant and ζ(3) are outside this language.

A strict interval separation proves a sign. A zero needs either an exact
singleton, an algebraic calculation or a checked identity on the selected
branch. **Termination of the general identity search is conditional on
complex Schanuel.** Returned answers rely on exact identities and certified
bounds. This project has not independently verified the cited manuscript.
The proof checker shares code and dependencies with the solver. The
implementation has tests and a mathematical design argument, with no
formal verification or independent audit.

Precision grows on demand. Memory, time and native machine limits still
apply. Large elimination problems, close conjugates and very long outputs
can be expensive. The general real API has no fixed precision ceiling or
wall-clock guarantee. Compiled input and output scales support up to
100,000 places, subject to the chosen plan limits. The web UI limits each calculation to 15 seconds,
10,000 fractional places and, on Linux, 768 MiB of address space. It
returns an error when it cannot produce a verified answer. The local
calculator is intended for one computer. Avoid exposing it to a network.

FLINT uses an ambient precision context. Calls through the library
coordinate changes with a lock. Avoid concurrently changing `flint.ctx`
from outside the library. Separate processes are appropriate for CPU-bound
parallel work. For unfamiliar inputs, isolate evaluation and set resource
limits. The parser uses a dedicated grammar with no Python `eval`.

## Verification and further reading

```sh
python -m pip install -e '.[test]'
python -m pytest -q
python examples/recipes.py
python examples/compiled.py
python examples/checkout.py
python benchmarks/stress.py
python benchmarks/stress_plans.py
python benchmarks/stress_guards.py
python benchmarks/plans.py --repeats 9
python benchmarks/checkout.py --rows 10000 --repeats 11
python benchmarks/bench.py --repeats 9
```

For optional browser checks, install `.[browser]` and run
`python -m playwright install chromium`. Start `exactmath --web`, then pass
its printed URL to `python tests/browser_smoke.py URL`.

[DESIGN.md](DESIGN.md) gives the tower construction, termination argument
and evidence model. [STATUS.md](STATUS.md) records the test runs and known
limits. [The recipes](examples/recipes.py) show compounding, a geometric
orientation predicate, a double-rounding trap and polynomial roots.
[Benchmark data](benchmarks/results.json) records the environment, batch
sizes and warm timings. [Plan measurements](benchmarks/plan_results.json)
separate build, verification, repeated calls and calculator parsing.
[Checkout measurements](benchmarks/checkout_results.json) compare four
separate calls with one shared plan. For the third comparison, add
`--baseline-python /path/to/old/environment/bin/python` to the checkout
benchmark, using an environment with ExactMath 0.2.0 installed.
