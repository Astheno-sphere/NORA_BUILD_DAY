"""Grieg (and any PSV operator): offshore supply fuel under North Sea weather.

Rushing at full speed to an installation and then holding on DP waiting for the waves to drop
burns fuel twice. A weather-aware speed choice (slow down when the window opens later anyway)
saves fuel without losing the schedule. Simulated across many winters with common random numbers;
PSV wave limits from the sourced bands in offshore_simulations (Gribkovskaia 2022).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..core import Result
from ..engines.ensemble import run_ensemble
from ..engines.routing import haversine_km
from ..engines.weather import psv_effect, synthetic_hs, wait_for_window

BASE = (5.00, 60.42)       # supply base west of Bergen (illustrative)
SITES = [(3.55, 60.65), (2.80, 60.55), (2.95, 60.85), (3.30, 61.05)]   # synthetic installations
K_SAIL = 0.80 / 13 ** 3    # t fuel per hour = K v^3 (about 0.8 t/h at 13 kn)
DP_T_PER_H = 0.30          # holding on DP / servicing
PORT_T_PER_H = 0.05
CO2 = 3.206                # t CO2 per t MGO
SERVICE_H = 6
HS_SERVICE_LIMIT = 4.5     # offloading stops at or above this (vendored PSV band)
DEADLINE_H = 44           # base back within 44 h (next load-out)


def _legs() -> list[float]:
    pts = [BASE] + SITES + [BASE]
    return [float(haversine_km(a[0], a[1], b[0], b[1]) / 1.852) for a, b in zip(pts[:-1], pts[1:])]


def _leg(hs: np.ndarray, t: int, nm: float, v: float, service: bool) -> tuple[int, float, int]:
    """Sail one leg from hour t at set speed v, then (if service) wait for a window and service.
    Returns (t_end, fuel, dp_wait_h)."""
    eff = psv_effect(float(hs[min(t, len(hs) - 1)]))
    v_eff = max(v + eff["speed_delta_kn"], 6.0)
    sail_h = nm / v_eff
    fuel = K_SAIL * v_eff ** 3 * sail_h
    t += int(np.ceil(sail_h))
    w = 0
    if service:
        w = wait_for_window(hs, min(t, len(hs) - 1), HS_SERVICE_LIMIT, SERVICE_H)
        fuel += DP_T_PER_H * (w + SERVICE_H)
        t += w + SERVICE_H
    return t, fuel, w


def _voyage(hs: np.ndarray, policy: str, speeds=(10.0, 12.0, 14.0)) -> dict:
    legs = _legs()
    t, fuel, dp_wait = 0, 0.0, 0.0
    for i, nm in enumerate(legs):
        service = i < len(legs) - 1
        if policy == "fast":
            v = max(speeds)
        elif policy == "slow":
            v = min(speeds)
        else:
            # Rollout with a perfect forecast: for each candidate speed on this leg, sail the rest at full
            # speed; keep the cheapest candidate that still makes the deadline (else the fastest).
            best = None
            for cand in speeds:
                tt, f, _ = _leg(hs, t, nm, cand, service)
                for j in range(i + 1, len(legs)):
                    tt, _, _ = _leg(hs, tt, legs[j], max(speeds), j < len(legs) - 1)
                key = (tt > DEADLINE_H, f if tt <= DEADLINE_H else -cand)
                if best is None or key < best[0]:
                    best = (key, cand)
            v = best[1]
        t, f, w = _leg(hs, t, nm, v, service)
        fuel += f; dp_wait += w
    return {"fuel_t": fuel, "co2_t": fuel * CO2, "voyage_h": float(t), "dp_wait_h": dp_wait,
            "late": float(t > DEADLINE_H)}


def run(n_winters: int = 80, seed: int = 3) -> Result:
    rng = np.random.default_rng(seed)
    scen = [{"hs": synthetic_hs(24 * 10, mean_hs=float(rng.uniform(2.2, 3.4)), seed=int(rng.integers(1e9)))["hs_m"].to_numpy()}
            for _ in range(n_winters)]
    pols = {p: (lambda sc, p=p: _voyage(sc["hs"], p)) for p in ("fast", "slow", "weather_aware")}
    ens = run_ensemble(pols, scen)
    s = ens.summary()
    c = ens.compare("weather_aware", "fast", "fuel_t")
    kpis = {}
    for p in s.index:
        kpis[f"{p}_fuel_t_mean"] = float(s.loc[p, ("fuel_t", "mean")])
        kpis[f"{p}_late_share"] = float(s.loc[p, ("late", "mean")])
        kpis[f"{p}_dp_wait_h_mean"] = float(s.loc[p, ("dp_wait_h", "mean")])
    kpis.update({"fuel_saving_vs_fast_t": -c.mean_diff, "saving_ci_low_t": -c.ci_high, "saving_ci_high_t": -c.ci_low,
                 "co2_saving_vs_fast_t": -c.mean_diff * CO2, "route_nm": sum(_legs())})
    table = s.copy(); table.columns = [f"{a}_{b}" for a, b in table.columns]
    return Result(
        company="Grieg (offshore)",
        problem="Cut PSV fuel by choosing speed per leg with the weather, without missing the schedule",
        approach=["Baseline: full speed every leg, then wait on DP for the window",
                  "Simulate: 80 synthetic winters, sourced PSV wave bands (speed loss, service factor, WOW at Hs >= 4.5 m)",
                  "Optimise: per-leg speed by rollout (cheapest speed that still makes the 44 h return); paired comparison"],
        kpis=kpis,
        data_source="synthetic Hs (NORA3 hindcast via fetch-data workflow; AIS speeds via BarentsWatch for calibration)",
        assumptions=[c.text(), "Weather-aware policy uses a perfect wave forecast for the voyage (forecast error is the next test)",
                     "Fuel curve K v^3 at 0.8 t/h @ 13 kn, DP 0.3 t/h: replace with their noon reports",
                     "Installations and base are synthetic points west of Bergen"],
        pilot="Two PSVs, one winter of noon reports + AIS + NORA3 at the installations -> learned fuel curve and policy back-test",
        table=table.reset_index(),
    )
