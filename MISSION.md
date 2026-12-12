# Exact elementary real arithmetic

Keep each calculation exact until the caller chooses how to round it.
For example, a calculator can show one third as 0.33, multiply the
stored value by three, and return exactly 1. A comparison should still
decide whether two values are equal when every digit displayed so far
agrees.

## Mathematical contract

Represent a number by a finite expression in the elementary language
defined in [the design](DESIGN.md). Compute certified enclosures at
arbitrary working precision, subject to available resources.

To compare two expressions, enclose their difference. An interval lying
strictly on one side of zero proves the sign. An interval containing zero
leaves the question open. For equality, look for a checkable algebraic
identity that respects the chosen roots and logarithm branches. Increase
precision and advance the search until one route proves the answer.
Report domain errors and resource limits explicitly.

The general termination argument relies on the complex form of
[Schanuel's conjecture](https://en.wikipedia.org/wiki/Schanuel%27s_conjecture).
An individual checked identity or a separating interval supplies its own
evidence. The termination argument gives no practical bound on the time
needed to find a proof.

## Milestones

1. Enclose arithmetic and elementary functions with outward-rounded
   dyadic intervals. Check them against independent directed rounding.
2. Implement exact real and complex algebraic arithmetic. Use polynomial
   root isolation to distinguish conjugates.
3. Decide signs in elementary towers. Check polynomial witnesses and
   all domain and branch conditions. Include identities such as
   `atan(1/2) + atan(1/3) = π/4` and nearby unequal expressions.
4. Use exact comparisons at rounding boundaries for decimal and other
   radices, IEEE 754 binary32 and binary64. Cover midpoint ties, directed
   rounding, signed zero, subnormals and overflow.
5. Test adversarial examples, measure difficult cases and provide a
   calculator and an application interface. Document the supported
   language, assumptions and remaining limits in [the verification
   record](STATUS.md).
