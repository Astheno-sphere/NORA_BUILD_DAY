"""RAVEN: independent scientific critic for stored NORA runs.

RAVEN asks six review questions about one stored run and returns structured
findings. It never approves an operational decision and it cannot authenticate
the reviewer behind an independent check.
"""
from __future__ import annotations

from typing import Any

from ..provenance import provenance_issues
from ..science.workflow import REQUIRED_CHECKS

SCHEMA = "nbd.raven.v1"
QUESTIONS = (
    ("data_authenticity", "Is the underlying data authentic, suitable and sufficiently complete?"),
    ("assumption_justification", "Are the governing scientific assumptions justified?"),
    ("implementation_fidelity", "Does the implementation correctly represent the mathematical model?"),
    ("independent_reproduction", "Can an independent method reproduce the result?"),
    ("robustness", "Does the result remain credible under changed conditions?"),
    ("decision_suitability", "Is the result suitable for the actual decision being made?"),
)
_LABELS = dict(QUESTIONS)
_STATUSES = frozenset({"pass", "fail", "unknown"})


def _finding(question: str, status: str, detail: str) -> dict[str, str]:
    if status not in _STATUSES or question not in _LABELS:
        raise ValueError("invalid RAVEN finding")
    return {"question": question, "question_label": _LABELS[question],
            "status": status, "detail": detail}


def review_run(record: dict[str, Any] | None, run_id: str | None = None) -> dict[str, Any]:
    """Return a conservative scientific critique of one loaded run record."""
    if record is None:
        return {"schema": SCHEMA, "run_id": run_id, "verdict": "not_found",
                "claim_scope": None, "operational_approved": False, "findings": []}
    if not isinstance(record, dict):
        raise TypeError("record must be a run dictionary or None")
    run_id = record.get("run_id") or run_id
    gated = record.get("all_passed") is True
    integrity = record.get("science_integrity")
    integrity = integrity if isinstance(integrity, dict) else {}
    surface = record.get("surface")
    findings: list[dict[str, str]] = []

    # 1. Data authenticity and provenance consistency.
    if not gated:
        findings.append(_finding("data_authenticity", "fail",
                                 "Run was refused by gates; no numbers may be reviewed."))
    else:
        issues = provenance_issues(str(record.get("data_source", "")), record.get("data_inputs", []))
        if issues:
            findings.append(_finding("data_authenticity", "fail",
                                     "Provenance is inconsistent: " + "; ".join(issues[:3]) + "."))
        else:
            levels = sorted({str(item.get("level")) for item in record.get("data_inputs", [])
                             if isinstance(item, dict)})
            if levels and set(levels) <= {"live", "cache"}:
                findings.append(_finding(
                    "data_authenticity", "unknown",
                    "Inputs are labelled live or cache; provider accuracy and suitability are not verified."))
            else:
                findings.append(_finding(
                    "data_authenticity", "unknown",
                    "Inputs include synthetic, assumed or labelled data; not observed company evidence."))

    # 2. Assumptions.
    assumptions = record.get("assumptions")
    if (gated and isinstance(assumptions, list) and assumptions
            and all(isinstance(item, str) and item.strip() for item in assumptions)):
        findings.append(_finding("assumption_justification", "unknown",
                                 "Assumptions are stated, not independently justified."))
    else:
        findings.append(_finding("assumption_justification", "fail",
                                 "No stated assumptions are bound to a gated run."))

    # 3. Implementation fidelity (hashes bind bytes, not mathematical fidelity).
    if gated and integrity.get("integrity_passed") is True and not integrity.get("failed_checks"):
        findings.append(_finding(
            "implementation_fidelity", "unknown",
            "Output hashes match the manifest; hashes do not prove mathematical fidelity."))
    else:
        findings.append(_finding("implementation_fidelity", "fail",
                                 "Output integrity check has not passed."))

    # 4. Independent reproduction.
    verification = integrity.get("verification")
    checks = verification.get("checks") if isinstance(verification, dict) else []
    passed_independent = {
        str(check.get("name")) for check in checks
        if isinstance(check, dict) and check.get("status") == "pass"
        and str(check.get("name", "")).startswith("independent:")
    } if isinstance(checks, list) else set()
    required = [f"independent:{name}" for name in REQUIRED_CHECKS]
    missing = [name.split(":", 1)[1] for name in required if name not in passed_independent]
    if gated and not missing:
        findings.append(_finding("independent_reproduction", "pass",
                                 "All required independent check reports are present and passing."))
    else:
        findings.append(_finding(
            "independent_reproduction", "unknown",
            "Missing independent checks: " + (", ".join(missing) if missing else "run not gated") + "."))

    # 5. Robustness (local sensitivity straddle only).
    distinct = surface.get("distinct_outcomes") if isinstance(surface, dict) else None
    if gated and type(distinct) is int and distinct >= 2:
        findings.append(_finding(
            "robustness", "pass",
            "Local sensitivity surface has at least two distinct outcomes; global robustness is not proved."))
    else:
        findings.append(_finding("robustness", "fail",
                                 "No non-degenerate sensitivity surface is bound to the run."))

    # 6. Decision suitability.
    if record.get("operational_approved") is True:
        findings.append(_finding("decision_suitability", "fail",
                                 "NORA never grants operational approval; the flag is invalid."))
    elif gated:
        findings.append(_finding(
            "decision_suitability", "unknown",
            "Method or research output only; field validation, operator review and measured outcomes are required."))
    else:
        findings.append(_finding("decision_suitability", "unknown",
                                 "Run is refused; not suitable for any decision."))

    if not gated:
        verdict = "refused"
    elif any(item["status"] == "fail" for item in findings):
        verdict = "rejected"
    elif any(item["status"] == "unknown" for item in findings):
        verdict = "requires_independent_review"
    else:
        verdict = "eligible_for_review"
    return {
        "schema": SCHEMA, "run_id": run_id, "verdict": verdict,
        "claim_scope": record.get("claim_scope"),
        "operational_approved": False, "findings": findings,
    }
