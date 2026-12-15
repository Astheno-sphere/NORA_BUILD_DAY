"""CI eval gate: run last-winter backtests and refuse regressions.

Run: python -m evals.backtest    (offline, deterministic synthetic benchmark)

This gate checks decisions, not code. It fails when a workflow is missing, a
backtest produces a non-finite value, regret exceeds its threshold, or a
calibration check falls outside its allowed band. It writes the report to
out/evals/backtest.json and out/evals/backtest.md so the results sit next to the
demo artifacts.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

GOLD = Path(__file__).resolve().with_name("data") / "backtest_gold.json"


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def check_records(records: list[dict[str, Any]], gold: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    by_name = {r.get("workflow"): r for r in records if isinstance(r, dict)}
    expected = set(gold.get("workflows", {}))
    missing = sorted(expected - set(by_name))
    extra = sorted(set(by_name) - expected)
    if missing:
        errors.append(f"missing workflows: {missing}")
    if extra:
        errors.append(f"unexpected workflows: {extra}")
    for name in sorted(expected & set(by_name)):
        rec = by_name[name]
        gate = gold["workflows"][name]
        if not str(rec.get("method") or "").strip():
            errors.append(f"{name}: missing method")
        if str(rec.get("data_source") or "") not in ("live", "cache", "synthetic", "mixed", "labelled"):
            errors.append(f"{name}: missing provenance label")
        if rec.get("data_source") == "synthetic" and "synthetic" not in str(rec.get("data_note") or "").lower():
            errors.append(f"{name}: synthetic label must stay loud")
        if not _finite(rec.get("chosen_value")):
            errors.append(f"{name}: chosen value is not finite")
        if not _finite(rec.get("regret")):
            errors.append(f"{name}: regret is not finite")
        else:
            regret = float(rec["regret"])
            if regret < -1e-6:
                errors.append(f"{name}: regret is negative ({regret:.6g})")
            if regret > float(gate["max_regret"]) + 1e-9:
                errors.append(f"{name}: regret {regret:.6g} exceeds gate {gate['max_regret']}")
        cal = rec.get("calibration") or {}
        if not _finite(cal.get("value")):
            errors.append(f"{name}: calibration value is not finite")
        else:
            value = float(cal["value"])
            lo, hi = float(gate["calibration_min"]), float(gate["calibration_max"])
            if not (lo - 1e-9 <= value <= hi + 1e-9):
                errors.append(f"{name}: calibration {value:.6g} outside gate [{lo}, {hi}]")
        if gate.get("require_calibration_pass", True) and not cal.get("passed"):
            errors.append(f"{name}: calibration marked failed: {cal.get('detail', '')}")
        if not str(cal.get("metric") or "").strip():
            errors.append(f"{name}: calibration metric is missing")
    if len(by_name) != len(records):
        errors.append("duplicate workflow names in backtest records")
    return errors


def run_gate(write: bool = True) -> dict[str, Any]:
    from nbd.backtest import backtest_all, write_report

    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    records = backtest_all()
    errors = check_records(records, gold)
    report_path = str(write_report(records)) if write else None
    return {
        "passed": not errors,
        "errors": errors,
        "workflows": len(records),
        "data_source": "synthetic",
        "report": report_path,
        "window": gold.get("window"),
        "results": {
            r["workflow"]: {
                "regret": r["regret"],
                "regret_reference": r["regret_reference"],
                "calibration": r["calibration"]["metric"],
                "calibration_value": r["calibration"]["value"],
                "calibration_passed": r["calibration"]["passed"],
            }
            for r in records
        },
    }


def main() -> int:
    result = run_gate(write=True)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
