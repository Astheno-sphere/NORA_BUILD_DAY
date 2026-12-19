"""Decision-weighted error: plan on the forecast, pay on the truth.

MAPE weights every hour equally. The decision does not. Every NORA problem is a threshold
crossing, so error far from the threshold is free and error at it is expensive.

Layer: engines. No I/O, no network, no solver report trusted.

Provenance: relayed by Arshad 2026-12-04 (Qwen packet, same code as the earlier
Claude v2 packet). Absorbed by Nordlys on branch absorb/qwen-v1 after signature
verification against engines/forecast.py and engines/optimise.py. Not executed
on the VM; GitHub CI is the executor.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
import numpy as np
import pandas as pd


def soc_check(plan, cap_kwh, eta=0.92, soc0=0.5, tol=1e-6):
    """G2: re-derive state of charge from the hourly plan.

    Malformed vectors/parameters are violations, never silently skipped by zip.
    This checks energy bounds and signs only, not full grid or equipment feasibility.
    """
    try:
        pars = np.asarray([cap_kwh, eta, soc0, tol], dtype=float)
    except (TypeError, ValueError, OverflowError):
        return ["invalid SOC parameters"]
    if (pars.shape != (4,) or not np.isfinite(pars).all() or pars[0] < 0
            or not 0 < pars[1] <= 1 or not 0 <= pars[2] <= 1 or pars[3] < 0):
        return ["invalid SOC parameters"]
    cap_kwh, eta, soc0, tol = map(float, pars)
    try:
        charge = np.asarray(plan["charge"], dtype=float)
        discharge = np.asarray(plan["discharge"], dtype=float)
    except (KeyError, TypeError, ValueError, OverflowError):
        return ["missing or invalid charge/discharge vectors"]
    if (charge.ndim != 1 or discharge.ndim != 1 or charge.shape != discharge.shape
            or charge.size == 0):
        return ["charge/discharge vectors must be nonempty, one-dimensional and equal-length"]
    if not np.isfinite(charge).all() or not np.isfinite(discharge).all():
        return ["nonfinite charge/discharge"]
    if (charge < -tol).any() or (discharge < -tol).any():
        return ["negative charge/discharge"]
    s = soc0 * cap_kwh
    bad = []
    for t, (c, d) in enumerate(zip(charge, discharge)):
        s += eta * float(c) - float(d) / eta
        if not np.isfinite(s) or s < -tol or s > cap_kwh + tol:
            bad.append(f"t={t} soc={s:.3f} outside [0,{cap_kwh}]")
    return bad


def execute_dispatch(plan, truth_kw, limit_kw, voll_nok_per_kwh, price_nok_per_kwh):
    """Realised per-hour cost of a FIXED plan under the truth.

    Import is recomputed from the plan and the realised load. The solver's own grid_import
    is deliberately ignored: it was computed against the forecast, and quoting it is the
    open-loop bug this module exists to remove.

    Scope: no-export dispatch (Glitre). For export + peak-tariff cases (FUSen)
    extend before reuse.
    """
    g = np.clip(np.asarray(truth_kw, float) + np.asarray(plan["charge"], float)
                - np.asarray(plan["discharge"], float), 0, None)
    over = np.clip(g - limit_kw, 0, None)
    price = np.broadcast_to(np.asarray(price_nok_per_kwh, float), g.shape)
    return {"import_kw": g, "over_kw": over,
            "cost": price * g + voll_nok_per_kwh * over,
            "over_cost": voll_nok_per_kwh * over}


@dataclass
class Loop:
    """decide() sees only a forecast. execute() sees the truth. That separation is the point."""
    truth: np.ndarray
    forecasts: dict
    decide: Callable
    execute: Callable
    cost_key: str = "cost"


def ladder(loop, oracle_name="oracle"):
    """Cost per rung, regret vs perfect foresight, share of the available prize captured.

    The oracle plans on the truth: an upper bound on any forecast, not a competitor.
    naive-to-oracle is the total prize. model-to-naive is what the model actually earns.
    """
    rows = {}
    for name, fc in {oracle_name: loop.truth, **loop.forecasts}.items():
        plan = loop.decide(np.asarray(fc, float))
        rows[name] = float(np.sum(loop.execute(plan, loop.truth)[loop.cost_key]))
    base = rows[oracle_name]
    naive = rows.get("naive", rows.get("persistence"))
    prize = (naive - base) if naive is not None else float("nan")
    out = []
    for name, c in rows.items():
        regret = c - base
        share = (1 - regret / prize) if prize and prize > 0 else float("nan")
        out.append({"rung": name, "cost": c, "regret_vs_oracle": regret, "capture_share": share})
    return pd.DataFrame(out).set_index("rung")


def decompose(loop, rung="model", limit=None):
    """Per-step regret. Sort by it to name the handful of steps carrying the whole loss.

    `distance` is realised value minus threshold: regret should concentrate near zero.
    """
    pm = loop.decide(np.asarray(loop.forecasts[rung], float))
    po = loop.decide(loop.truth)
    cm = loop.execute(pm, loop.truth)["cost"]
    co = loop.execute(po, loop.truth)["cost"]
    df = pd.DataFrame({"truth": loop.truth, "forecast": loop.forecasts[rung],
                       "cost_rung": cm, "cost_oracle": co, "regret": cm - co})
    if limit is not None:
        df["distance"] = df["truth"] - limit
    return df


def crossing_probability(pred, residuals, limit):
    """P(value > limit) from held-out residuals (truth - pred), +1 finite-sample correction.

    Exchangeability-based, not a calibrated conditional probability: it assumes calibration
    residuals represent the deployment window. Say that when you quote it. Feed it to a
    chance constraint or a safety margin and let the company pick the risk it accepts.
    """
    r = np.sort(np.asarray(residuals, float))
    n = len(r)
    need = np.asarray(limit, float) - np.asarray(pred, float)
    idx = np.searchsorted(r, need, side="left")
    return (n - idx + 1.0) / (n + 1.0)


def conformal_band(pred, residuals, alpha=0.1):
    """Split-conformal interval: distribution-free marginal coverage 1-alpha."""
    a = np.abs(np.asarray(residuals, float))
    n = len(a)
    k = int(np.ceil((n + 1) * (1 - alpha)))
    q = np.sort(a)[min(k, n) - 1]
    p = np.asarray(pred, float)
    return p - q, p + q
