"""Certified arithmetic for closed elementary expressions."""

from ._audit import ArithmeticAudit, AuditError, audit_budget
from .algebraic import Algebraic, RootBox, resultant, square_free, subresultants
from .ball import Ball, Dyadic, Indeterminate
from .calculator import calc
from .compiler import (
    Analysis,
    BatchPlan,
    Bounds,
    CompileError,
    Diagnostic,
    Input,
    InputError,
    Plan,
    analyze,
    compile,
)
from .complex import Complex, i
from .decision import Decision
from .isolation import real_roots
from .parser import parse
from .printing import exact_rational
from .real import (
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
    log,
    pi,
    root,
    sin,
    sinh,
    sqrt,
    tan,
    tanh,
)
from .rounding import Rounding
from .tracing import function

__all__ = [
    "Algebraic",
    "Analysis",
    "ArithmeticAudit",
    "AuditError",
    "Ball",
    "BatchPlan",
    "Bounds",
    "CompileError",
    "Complex",
    "Decision",
    "Diagnostic",
    "DomainError",
    "Dyadic",
    "Indeterminate",
    "Input",
    "InputError",
    "Ordering",
    "Plan",
    "Real",
    "RootBox",
    "Rounding",
    "acos",
    "analyze",
    "asin",
    "atan",
    "audit_budget",
    "calc",
    "cmp",
    "compile",
    "cos",
    "cosh",
    "e",
    "exact_rational",
    "exp",
    "function",
    "i",
    "log",
    "parse",
    "pi",
    "real_roots",
    "resultant",
    "root",
    "sin",
    "sinh",
    "sqrt",
    "square_free",
    "subresultants",
    "tan",
    "tanh",
]
