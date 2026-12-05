"""Deterministic evaluation of demo outputs (no LLM judge).

Grades every Result on the contract the gates enforce: finite KPIs,
honest data_source, assumptions present, pilot stated. Writes a JSON
score report; exit 1 if any demo fails a hard check.
Provenance: eval-framework pattern from FareedKhan-dev/
production-grade-agentic-system, made deterministic for CI, 2026-12-06.
Run: python -m evals.grade   (offline; NBD_OFFLINE respected)
"""
from __future__ import annotations
import json, os, sys
os.environ.setdefault("NBD_OFFLINE", "1")
import numpy as np
from nbd.solutions import SOLUTIONS


def grade_one(name, r):
    checks = {
        "kpis_present": bool(r.kpis),
        "kpis_finite": all(np.isfinite(v) for v in r.kpis.values()),
        "data_source_labelled": bool(r.data_source.strip()),
        "assumptions_present": len(r.assumptions) >= 1,
        "pilot_stated": bool(r.pilot.strip()),
        "approach_three_layers": len(r.approach) >= 3,
    }
    hard = ["kpis_present", "kpis_finite", "data_source_labelled"]
    return {"demo": name, "checks": checks, "passed": all(checks[k] for k in hard),
            "score": round(sum(checks.values()) / len(checks), 3), "data_source": r.data_source}


def main() -> int:
    rows = [grade_one(n, SOLUTIONS[n]()) for n in sorted(SOLUTIONS)]
    report = {"demos": rows, "all_passed": all(r["passed"] for r in rows)}
    print(json.dumps(report, indent=2))
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
