"""Deterministic evaluation of demo outputs (no LLM judge).

Grades every Result on the contract the gates enforce: finite KPIs,
honest data_source, assumptions present, pilot stated. Writes a JSON
score report; exit 1 if any demo fails a hard check.
Provenance: eval-framework pattern from FareedKhan-dev/
production-grade-agentic-system, made deterministic for CI, 2026-12-06.
Run: python -m evals.grade   (offline; NBD_OFFLINE respected)
"""
from __future__ import annotations
import json, math, os, sys
from collections.abc import Mapping
from numbers import Real
os.environ.setdefault("NBD_OFFLINE", "1")
from nbd.provenance import provenance_issues


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _finite(value):
    try:
        return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _nonblank_list(values, minimum):
    return isinstance(values, (list, tuple)) and len(values) >= minimum and all(_text(v) for v in values)


SEVERITY = {
    "kpis_present": ("high", 4),
    "kpis_finite": ("critical", 8),
    "data_source_labelled": ("high", 4),
    "provenance_consistent": ("critical", 8),
    "assumptions_present": ("high", 4),
    "pilot_stated": ("medium", 2),
    "approach_three_layers": ("medium", 2),
}


def grade_one(name, r):
    """Structural demo QA. Passing does not certify a model or real-world outcome."""
    kpis = getattr(r, "kpis", None)
    source = getattr(r, "data_source", None)
    issues = provenance_issues(source, getattr(r, "data_inputs", None))
    has_kpis = isinstance(kpis, Mapping) and bool(kpis)
    checks = {
        "kpis_present": has_kpis,
        "kpis_finite": has_kpis and all(_text(k) and _finite(v) for k, v in kpis.items()),
        "data_source_labelled": _text(source),
        "provenance_consistent": not issues,
        "assumptions_present": _nonblank_list(getattr(r, "assumptions", None), 1),
        "pilot_stated": _text(getattr(r, "pilot", None)),
        "approach_three_layers": _nonblank_list(getattr(r, "approach", None), 3),
    }
    penalties = [
        {"check": k, "severity": severity, "weight": weight}
        for k, (severity, weight) in SEVERITY.items() if not checks[k]
    ]
    weight_sum = sum(weight for _, weight in SEVERITY.values())
    blocking = any(x["severity"] in ("critical", "high") for x in penalties)
    return {"demo": name, "checks": checks, "passed": not blocking,
            "score": round(1 - sum(p["weight"] for p in penalties) / weight_sum, 3),
            "penalties": penalties, "provenance_issues": issues,
            "data_source": source, "scope": "structural demo QA only"}


def main() -> int:
    from nbd.solutions import SOLUTIONS
    rows = [grade_one(n, SOLUTIONS[n]()) for n in sorted(SOLUTIONS)]
    report = {"demos": rows, "all_passed": all(r["passed"] for r in rows)}
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
