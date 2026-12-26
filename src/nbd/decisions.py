"""Decision return path: store a gated choice, its owner, review date and real outcome.

The engine already produces a defended decision with a run_id. This module closes
the loop after the meeting:

    open decision -> review date -> real outcome -> measured regret

A decision can cite only a gated run (``all_passed`` true). Regret is measured
against the better alternative when a counterfactual value is supplied. Without
a counterfactual it is the shortfall against the plan's forecast, never negative.
The ledger lives in ``out/decisions/ledger.json`` and is joined to the run by
``run_id``.
"""

from __future__ import annotations

import json
import math
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import system
from .config import settings

_LOCK = threading.Lock()

# Default primary KPI for a new decision. Callers can pass kpi= to override.
PRIMARY_KPI: dict[str, str] = {
    "fusen": "net_saving_nok_window",
    "fusen_install": "net_benefit_nok",
    "glitre": "energy_over_limit_after_kwh",
    "glitre_choices": "best_minus_runner_up_mnok",
    "vegvesen": "avoided_accidents_5y_optimised",
    "vegvesen_winter": "total_km_optimised",
    "statsbygg": "saving_gwh_optimised",
    "siemens": "mean_lead_time_h_ml",
    "grieg": "fuel_opt_t",
    "grieg_offshore": "fuel_saving_vs_fast_t",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _path() -> Path:
    return settings().out_dir / "decisions" / "ledger.json"


def _load() -> dict[str, Any]:
    path = _path()
    if not path.is_file():
        return {"schema_version": 1, "decisions": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": 1, "decisions": []}
    if not isinstance(data, dict) or not isinstance(data.get("decisions"), list):
        return {"schema_version": 1, "decisions": []}
    return data


def _save(data: dict[str, Any]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _clean_date(value: str) -> str:
    text = str(value or "").strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("review_date must be an ISO date, YYYY-MM-DD") from exc
    return parsed.isoformat()


def _direction(value: str | None, fallback: str) -> str:
    text = str(value or fallback or "").strip().lower()
    if text not in ("min", "max"):
        raise ValueError("direction must be 'min' or 'max'")
    return text


def _find(data: dict[str, Any], decision_id: str) -> dict[str, Any] | None:
    for item in data["decisions"]:
        if isinstance(item, dict) and item.get("decision_id") == decision_id:
            return item
    return None


def record_decision(run_id: str, choice: str, owner: str, review_date: str,
                    *, kpi: str | None = None, direction: str | None = None,
                    notes: str = "") -> dict[str, Any]:
    """Store one decision that cites a gated workflow run."""
    if not str(choice or "").strip():
        raise ValueError("choice is required")
    if not str(owner or "").strip():
        raise ValueError("owner is required")
    review = _clean_date(review_date)
    run = system.load_run(run_id)
    if run is None:
        raise ValueError(f"run {run_id!r} not found")
    if not run.get("all_passed"):
        raise ValueError("run was refused by gates; a decision cannot cite it")
    demo = str(run.get("demo") or "")
    rows = {str(row.get("key")): row for row in run.get("kpis", []) if isinstance(row, dict)}
    kpi_name = kpi or PRIMARY_KPI.get(demo)
    if not kpi_name or kpi_name not in rows:
        raise ValueError(f"KPI {kpi_name!r} not found in run {run_id!r}; choose from {', '.join(sorted(rows))}")
    row = rows[kpi_name]
    expected = float(row.get("value"))
    if not math.isfinite(expected):
        raise ValueError("expected KPI value is not finite")
    meta_direction = system.DEMO_META.get(demo, {}).get("direction", "min")
    direction = _direction(direction, meta_direction)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    decision = {
        "decision_id": f"dec-{demo}-{stamp}-{uuid.uuid4().hex[:4]}",
        "run_id": run_id,
        "demo": demo,
        "company": run.get("company"),
        "decision": run.get("decision"),
        "choice": str(choice).strip(),
        "owner": str(owner).strip(),
        "review_date": review,
        "expected_kpi": kpi_name,
        "expected_value": round(expected, 6),
        "unit": row.get("unit") or "",
        "direction": direction,
        "status": "open",
        "created_at": _now(),
        "notes": str(notes or "").strip(),
        "outcome": None,
    }
    with _LOCK:
        data = _load()
        data["decisions"].append(decision)
        data["updated_at"] = decision["created_at"]
        _save(data)
    return decision


def record_outcome(decision_id: str, observed_value: float, *,
                   counterfactual_value: float | None = None, note: str = "") -> dict[str, Any]:
    """Record the real outcome and compute measured regret, then close the loop."""
    try:
        observed = float(observed_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("observed_value must be a number") from exc
    if not math.isfinite(observed):
        raise ValueError("observed_value must be finite")
    counterfactual = None
    if counterfactual_value is not None:
        try:
            counterfactual = float(counterfactual_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("counterfactual_value must be a number") from exc
        if not math.isfinite(counterfactual):
            raise ValueError("counterfactual_value must be finite")
    with _LOCK:
        data = _load()
        decision = _find(data, decision_id)
        if decision is None:
            raise ValueError(f"decision {decision_id!r} not found")
        if decision.get("status") != "open":
            raise ValueError("decision is already reviewed")
        direction = str(decision.get("direction") or "min")
        expected = float(decision["expected_value"])
        if counterfactual is not None:
            if direction == "max":
                regret = max(0.0, counterfactual - observed)
            else:
                regret = max(0.0, observed - counterfactual)
            regret_kind = "counterfactual"
        else:
            if direction == "max":
                regret = max(0.0, expected - observed)
            else:
                regret = max(0.0, observed - expected)
            regret_kind = "plan_forecast"
        closed = _now()
        decision["status"] = "reviewed"
        decision["closed_at"] = closed
        decision["outcome"] = {
            "observed_value": round(observed, 6),
            "counterfactual_value": None if counterfactual is None else round(counterfactual, 6),
            "expected_value": round(expected, 6),
            "error_vs_expected": round(observed - expected, 6),
            "measured_regret": round(float(regret), 6),
            "regret_kind": regret_kind,
            "unit": decision.get("unit") or "",
            "note": str(note or "").strip(),
            "recorded_at": closed,
        }
        data["updated_at"] = closed
        _save(data)
    return decision


def list_decisions(status: str | None = None) -> list[dict[str, Any]]:
    with _LOCK:
        decisions = [d for d in _load()["decisions"] if isinstance(d, dict)]
    if status:
        decisions = [d for d in decisions if d.get("status") == status]
    return sorted(decisions, key=lambda d: (str(d.get("review_date") or ""), str(d.get("created_at") or "")))


def get_decision(decision_id: str) -> dict[str, Any] | None:
    with _LOCK:
        return _find(_load(), decision_id)


def summary() -> dict[str, Any]:
    decisions = list_decisions()
    return {
        "total": len(decisions),
        "open": sum(1 for d in decisions if d.get("status") == "open"),
        "reviewed": sum(1 for d in decisions if d.get("status") == "reviewed"),
        "decisions": decisions,
    }
