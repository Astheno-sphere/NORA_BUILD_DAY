"""Decision evals: backtest every workflow on last winter (2025-12-01).

Tests check code. This module checks decisions. Each backtest uses a fixed
synthetic winter benchmark so CI is deterministic and every run can be compared.
The output is labelled ``synthetic``: it is a method check, not company evidence.
When real winter data is connected, the same harness can be rerun with that data.

Regret means extra loss of the chosen decision against a reference. References
are named on every record: ``oracle`` (hindsight best) or ``baseline`` (current
practice). Calibration checks the reliability of the workflow's prediction or
plan on held-out winter data. All numbers are method checks until real data lands.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor

from .config import settings
from .connectors import synthetic as syn
from .engines.anomaly import health_scores
from .engines.forecast import calendar_features, gbm_forecast
from .engines.optimise import battery_dispatch, knapsack_select, speed_plan
from .engines.regret import conformal_band, execute_dispatch
from .engines.routing import distance_matrix, solve_cvrp
from .engines.weather import synthetic_hs
from .solutions import fusen_install as fi_sol
from .solutions import glitre_choices as gc_sol
from .solutions import grieg_offshore as go_sol
from .solutions import vegvesen_winter as vw_sol

WINTER_START = "2025-12-01"
WINTER_END = "2026-02-28"
WINDOW_DAYS = 14


def _calibration(metric: str, value: float, target: float, tolerance: float, detail: str) -> dict[str, Any]:
    value = float(value)
    passed = math.isfinite(value) and abs(value - float(target)) <= float(tolerance) + 1e-9
    return {
        "metric": metric, "value": round(value, 6), "target": round(float(target), 6),
        "tolerance": round(float(tolerance), 6), "passed": bool(passed), "detail": detail,
    }


def _record(workflow: str, method: str, kpi_name: str, unit: str, direction: str,
            baseline: float | None, chosen: float | None, oracle: float | None, regret: float | None,
            regret_reference: str, calibration: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    return {
        "workflow": workflow,
        "window": {"label": "last winter", "start": WINTER_START, "end": WINTER_END,
                   "benchmark": f"{WINDOW_DAYS}-day / winter-week synthetic benchmark"},
        "method": method,
        "data_source": "synthetic",
        "data_note": "Method backtest on seeded synthetic winter data; not a company result.",
        "kpi": {"name": kpi_name, "unit": unit, "direction": direction},
        "baseline_value": None if baseline is None else round(float(baseline), 6),
        "chosen_value": None if chosen is None else round(float(chosen), 6),
        "oracle_value": None if oracle is None else round(float(oracle), 6),
        "regret": None if regret is None else round(float(regret), 6),
        "regret_reference": regret_reference,
        "calibration": calibration,
        "notes": notes,
    }


def _execute_battery(plan: dict, load: np.ndarray, pv: np.ndarray, price: np.ndarray,
                     tariff: float, export_factor: float = 0.9) -> float:
    net = np.asarray(load, float) + np.asarray(plan["charge"], float) - np.asarray(plan["discharge"], float) - np.asarray(pv, float)
    imp = np.clip(net, 0, None)
    exp = np.clip(-net, 0, None)
    return float(price @ imp - export_factor * price @ exp + tariff * float(imp.max()))


# ------------------------------------------------------------------- backtests
def backtest_fusen() -> dict[str, Any]:
    hours = 24 * WINDOW_DAYS
    pv = syn.pv_production(WINTER_START, hours, kwp=400, seed=3)["pv_kwh"].to_numpy(float)
    price = syn.spot_prices(WINTER_START, hours, seed=1)["nok_per_kwh"].to_numpy(float)
    temp = syn.temperature(WINTER_START, hours, seed=2)["air_temperature"]
    load = syn.building_load(WINTER_START, hours, base_kw=260, seed=4, temp=temp)["load_kw"].to_numpy(float)

    # Forecast: day-ahead prices are known for the window; PV and load come from a
    # 10-scenario prior-winter ensemble (weather uncertainty).
    n_ens = 10
    pv_fc = np.mean([
        syn.pv_production("2025-11-24", hours, kwp=400, seed=13 + i)["pv_kwh"].to_numpy(float)
        for i in range(n_ens)
    ], axis=0)
    load_fc = np.mean([
        syn.building_load("2025-11-24", hours, base_kw=260, seed=14 + i,
                          temp=syn.temperature("2025-11-24", hours, seed=12 + i)["air_temperature"])["load_kw"].to_numpy(float)
        for i in range(n_ens)
    ], axis=0)
    tariff = 90.0 * WINDOW_DAYS / 30.0
    truth_plan = battery_dispatch(price, load, pv, cap_kwh=400, p_kw=200, peak_tariff_nok_per_kw=tariff)
    forecast_plan = battery_dispatch(price, load_fc, pv_fc, cap_kwh=400, p_kw=200,
                                     peak_tariff_nok_per_kw=tariff)
    baseline = _execute_battery({"charge": np.zeros(hours), "discharge": np.zeros(hours)},
                                load, pv, price, tariff)
    chosen = _execute_battery(forecast_plan, load, pv, price, tariff)
    oracle = _execute_battery(truth_plan, load, pv, price, tariff)
    pred_saving = float(forecast_plan["base_cost"] - forecast_plan["cost"])
    real_saving = baseline - chosen
    ratio = real_saving / pred_saving if abs(pred_saving) > 1e-6 else 0.0
    calibration = _calibration(
        "saving_ratio", ratio, 1.0, 0.25,
        f"realised winter saving {real_saving:,.0f} NOK vs forecast saving {pred_saving:,.0f} NOK",
    )
    return _record(
        "fusen", "plan battery on a 10-scenario prior-winter PV/load ensemble and day-ahead prices, pay on winter truth",
        "cost_with_battery_nok", "NOK", "min", baseline, chosen, oracle,
        max(0.0, chosen - oracle), "oracle", calibration,
        ["PV, load and price are seeded synthetic winter series.",
         "Day-ahead prices are treated as known; PV and load use a 10-scenario prior-winter ensemble."],
    )


def backtest_fusen_install() -> dict[str, Any]:
    sites, waste = fi_sol._portfolio(6, seed=41)
    measures = fi_sol._measure_table(sites, waste)
    baseline = float(waste["nok"].sum())
    rng = np.random.default_rng(141)
    measures["realised_saving_nok"] = measures["saving_nok"] * rng.uniform(0.85, 1.15, len(measures))
    cost = measures["cost_nok"].to_numpy(float)
    budget = 25000.0
    pick = knapsack_select(measures["saving_nok"].to_numpy(float), cost, budget)
    oracle_pick = knapsack_select(measures["realised_saving_nok"].to_numpy(float), cost, budget)
    chosen_saving = float(measures.loc[pick, "realised_saving_nok"].sum())
    oracle_saving = float(measures.loc[oracle_pick, "realised_saving_nok"].sum())
    predicted = float(measures.loc[pick, "saving_nok"].sum())
    chosen = baseline - chosen_saving
    oracle = baseline - oracle_saving
    ratio = chosen_saving / predicted if predicted > 0 else 0.0
    calibration = _calibration(
        "saving_ratio", ratio, 1.0, 0.20,
        f"realised saving {chosen_saving:,.0f} NOK vs predicted {predicted:,.0f} NOK",
    )
    return _record(
        "fusen_install", "knapsack on predicted installation savings, paid on perturbed savings",
        "waste_after_nok", "NOK", "min", baseline, chosen, oracle, max(0.0, chosen - oracle),
        "oracle", calibration,
        ["Synthetic site waste streams and measure effect sizes; truth is predicted saving with seeded +/-15 % noise.",
         "Regret is the extra waste cost against the hindsight measure portfolio on the same budget."],
    )



# A complete synthetic week is reserved for evaluation; earlier winters are
# independent calibration trajectories. Fix these starts and seeds before
# scoring. Do not choose calibration residuals based on the current holdout.
_GLITRE_HOURS = 24 * 42
_GLITRE_CALIBRATION_YEARS = (2021, 2022, 2023, 2024)


def _glitre_load(start: str, temperature_seed: int, load_seed: int) -> pd.DataFrame:
    temp = syn.temperature(start, _GLITRE_HOURS, seed=temperature_seed)
    load = syn.building_load(start, _GLITRE_HOURS, base_kw=900, seed=load_seed,
                             temp=temp["air_temperature"])
    load["load_kw"] *= 1.0 + 0.15 * np.sin(np.arange(_GLITRE_HOURS) / _GLITRE_HOURS * np.pi)
    return load


def _glitre_calibration_residuals(model, horizon_hours: int) -> np.ndarray:
    """Fixed-model, independent historical synthetic calibration (no holdout labels).

    Match the phase of the winter trajectory, as a within-week split makes
    calibration residuals unrepresentative under the injected seasonal trend.
    Hourly errors are serially dependent, so reported coverage is empirical,
    not a finite-sample guarantee for a real feeder or even every future week.
    """
    if not 0 < horizon_hours <= _GLITRE_HOURS - 168:
        raise ValueError("invalid Glitre calibration horizon")
    residuals = []
    for i, year in enumerate(_GLITRE_CALIBRATION_YEARS):
        d = _glitre_load(f"{year}-12-01", 101 + i, 201 + i)
        # Same features as gbm_forecast; all target lags for a 24-hour forecast
        # were observable at the start of the corresponding forecast block.
        d["lag24"] = d["load_kw"].shift(24)
        d["lag168"] = d["load_kw"].shift(168)
        X = pd.concat([calendar_features(d["time"]),
                       d[["lag24", "lag168", "air_temperature"]]], axis=1)
        pred = model.predict(X.iloc[-horizon_hours:])
        residuals.append(d["load_kw"].iloc[-horizon_hours:].to_numpy(float) - pred)
    return np.concatenate(residuals)


def _glitre_forecast_and_calibration(load: pd.DataFrame) -> tuple[dict, float, np.ndarray]:
    """Fit once on the training prefix; never tune on the final-week outcomes."""
    fc = gbm_forecast(load, "load_kw", exog=["air_temperature"])
    horizon = len(fc["actual"])
    if horizon != 168:
        raise ValueError("Glitre benchmark requires an untouched final 168-hour week")
    # Placeholder feeder capacity must be determined before the test week.
    history = load["load_kw"].iloc[:-horizon]
    limit = float(np.quantile(history, 0.98) + 0.5 * 150.0)
    return fc, limit, _glitre_calibration_residuals(fc["model"], horizon)


def _glitre_day_ahead_cost(price: np.ndarray, forecast: np.ndarray, truth: np.ndarray,
                          limit: float) -> float:
    """Commit one 24h plan at a time, carrying state of charge between plans."""
    if len(price) != len(forecast) or len(truth) != len(forecast) or len(forecast) % 24:
        raise ValueError("Glitre dispatch requires aligned complete day-ahead blocks")
    total, soc0 = 0.0, 0.5
    for start in range(0, len(truth), 24):
        block = slice(start, start + 24)
        plan = battery_dispatch(price[block], forecast[block], None, cap_kwh=600, p_kw=200,
                                soc0=soc0, allow_export=False, import_limit_kw=limit,
                                over_limit_penalty=50.0)
        total += float(np.sum(execute_dispatch(plan, truth[block], limit, 50.0, price[block])["cost"]))
        soc0 = float(plan["soc"][-1] / 600.0)
    return total


def backtest_glitre() -> dict[str, Any]:
    load = _glitre_load(WINTER_START, 2, 11)
    prices = syn.spot_prices(WINTER_START, _GLITRE_HOURS, seed=1)
    fc, limit, calibration_residuals = _glitre_forecast_and_calibration(load)
    price_series = pd.Series(prices["nok_per_kwh"].to_numpy(float), index=pd.to_datetime(prices["time"]))
    price_series = price_series[~price_series.index.duplicated(keep="first")]
    price = price_series.reindex(pd.DatetimeIndex(pd.to_datetime(fc["time"]))).to_numpy(float)
    if not np.isfinite(price).all():
        raise ValueError("missing or invalid synthetic day-ahead price")
    truth = fc["actual"] + 150.0

    baseline = _glitre_day_ahead_cost(price, fc["baseline"] + 150.0, truth, limit)
    chosen = _glitre_day_ahead_cost(price, fc["pred"] + 150.0, truth, limit)
    # A full-week perfect-foresight plan is a lower bound, not a deployable policy.
    oracle_plan = battery_dispatch(price, truth, None, cap_kwh=600, p_kw=200, allow_export=False,
                                   import_limit_kw=limit, over_limit_penalty=50.0)
    oracle = float(np.sum(execute_dispatch(oracle_plan, truth, limit, 50.0, price)["cost"]))
    lo, hi = conformal_band(fc["pred"], calibration_residuals, alpha=0.1)
    coverage = float(np.mean((fc["actual"] >= lo) & (fc["actual"] <= hi)))
    calibration = _calibration(
        "conformal_coverage_90", coverage, 0.90, 0.15,
        f"Nominal 90% fixed-model band from {len(calibration_residuals)} historical synthetic "
        f"errors (four matched prior winters); checked on held-out {len(truth)}-hour week; "
        f"mean interval width {float(np.mean(hi - lo)):.1f} kW; empirical coverage only.",
    )
    return _record(
        "glitre", "day-ahead dispatch on an untouched final week of a 6-week synthetic winter load",
        "cost_model_nok", "NOK", "min", baseline, chosen, oracle,
        max(0.0, chosen - oracle), "oracle", calibration,
        ["Synthetic winter temperature, load and prices; realised temperatures/prices are treated "
         "as perfect day-ahead covariate forecasts.",
         "One fixed model trained before the test week; historical independent synthetic winters calibrate "
         "its residual band. Serial dependence and synthetic distribution limit external validity.",
         "Placeholder import limit estimated from training history only. Daily plans carry battery "
         "state of charge; the oracle has perfect full-week foresight."],
    )


def backtest_glitre_choices() -> dict[str, Any]:
    n = 60
    scen = gc_sol._scenarios(n, seed=42)
    prices = syn.spot_prices(WINTER_START, 7, seed=1)["nok_per_kwh"].to_numpy(float)
    if len(prices) != gc_sol.HOURS:
        prices = np.full(gc_sol.HOURS, 0.5)
    yearly = gc_sol.WEEKS_AT_RISK
    voll = 60.0
    limit_kw = 1250.0
    base_kw = 900.0

    def over_cost(over_kwh_week: float) -> float:
        return over_kwh_week * yearly * voll / 1e6

    def options_for(sc: dict) -> dict[str, float]:
        load = gc_sol._week(sc, base_kw, start=WINTER_START)
        over = np.clip(load - limit_kw, 0, None)
        r = battery_dispatch(prices, load, None, cap_kwh=1200.0, p_kw=400.0, allow_export=False,
                             import_limit_kw=limit_kw, over_limit_penalty=voll)
        batt_over = float(np.clip(r["grid_import"] - limit_kw, 0, None).sum())
        shaved = np.minimum(over, 300.0)
        rest = float((over - shaved).sum())
        flex_cost = 300.0 * 700.0 / 1e6 + shaved.sum() * yearly * 4.0 / 1e6 + over_cost(rest)
        return {
            "do_nothing": over_cost(over.sum()),
            "reinforce": gc_sol._annuity(14.0, 40),
            "battery": gc_sol._annuity(5.5, 15) + over_cost(batt_over),
            "flex": flex_cost,
        }

    rows = [options_for(sc) for sc in scen]
    costs = {opt: np.array([r[opt] for r in rows], float) for opt in rows[0]}
    select_n = n // 2
    select_mean = {opt: float(costs[opt][:select_n].mean()) for opt in costs}
    winner = min(select_mean, key=select_mean.get)
    confirm = slice(select_n, n)
    oracle_cost = np.min(np.vstack([costs[opt][confirm] for opt in costs]), axis=0)
    regret = float(np.mean(costs[winner][confirm] - oracle_cost))
    select_min = np.min(np.vstack([costs[opt][:select_n] for opt in costs]), axis=0)
    confirm_min = np.min(np.vstack([costs[opt][confirm] for opt in costs]), axis=0)
    win_select = float(np.mean(np.isclose(costs[winner][:select_n], select_min)))
    win_confirm = float(np.mean(np.isclose(costs[winner][confirm], confirm_min)))
    calibration = _calibration(
        "win_share_holdout", win_confirm, win_select, 0.25,
        f"winner {winner}; win share on select half {win_select:.2f} vs held-out confirm half {win_confirm:.2f}",
    )
    return _record(
        "glitre_choices", "split-half selection on 60 synthetic winter weeks", f"{winner}_cost_mnok_year",
        "MNOK/yr", "min", float(np.mean(costs["do_nothing"][confirm])), float(np.mean(costs[winner][confirm])),
        float(np.mean(oracle_cost)), regret, "oracle", calibration,
        ["Synthetic cold-week scenarios, load growth and new connections.",
         f"Selection on first {select_n} scenarios, regret and win share on last {n - select_n}."],
    )


def backtest_vegvesen() -> dict[str, Any]:
    seg = syn.road_segments(n=120, seed=5).copy()
    X = np.column_stack([np.log(seg["aadt"]), seg["speed_limit"] / 10, seg["curvature"],
                         seg["tunnel"].astype(int), seg["ice_days"] / 10])
    exposure = seg["length_km"].to_numpy(float)
    glm = PoissonRegressor(alpha=1e-3, max_iter=1000).fit(
        X, seg["accidents_5y"] / exposure, sample_weight=exposure)
    expected = glm.predict(X) * exposure
    k = 2.0
    w = k / (k + expected)
    seg["eb_risk_5y"] = w * expected + (1 - w) * seg["accidents_5y"]
    benefit = seg["eb_risk_5y"].to_numpy(float) * 0.30
    cost = seg["measure_cost_mnok"].to_numpy(float)
    pick = knapsack_select(benefit, cost, 60.0)
    oracle_pick = knapsack_select(seg["accidents_5y"].to_numpy(float) * 0.30, cost, 60.0)
    realized_chosen = float(seg.loc[pick, "accidents_5y"].sum() * 0.30)
    realized_oracle = float(seg.loc[oracle_pick, "accidents_5y"].sum() * 0.30)
    base_mask = np.zeros(len(seg), bool)
    spent = 0.0
    for i in seg["accidents_5y"].sort_values(ascending=False).index:
        if spent + cost[i] <= 60.0:
            base_mask[i] = True
            spent += cost[i]
    baseline_realized = float(seg.loc[base_mask, "accidents_5y"].sum() * 0.30)
    pred_total, obs_total = float(expected.sum()), float(seg["accidents_5y"].sum())
    ratio = pred_total / obs_total if obs_total > 0 else 0.0
    calibration = _calibration(
        "accident_rate_ratio", ratio, 1.0, 0.25,
        f"GLM expected total {pred_total:.1f} vs observed synthetic total {obs_total:.0f} accidents",
    )
    return _record(
        "vegvesen", "Poisson + empirical Bayes selection against a hindsight portfolio", "avoided_accidents_5y_optimised",
        "accidents / 5 yr", "max", baseline_realized, realized_chosen,
        realized_oracle, max(0.0, realized_oracle - realized_chosen), "oracle", calibration,
        ["Synthetic 120 road segments with seeded accident counts and costs.",
         "Oracle selects by observed accident count; this is an optimistic hindsight bound."],
    )


def _winter_benchmark(shift_km: float) -> dict[str, Any]:
    n_segments, n_trucks = 35, 5
    seg = vw_sol._segments(n_segments, seed=21)
    lon = np.r_[vw_sol.DEPOT[0], seg["lon"].to_numpy(float)]
    lat = np.r_[vw_sol.DEPOT[1], seg["lat"].to_numpy(float)]
    D = distance_matrix(lon, lat)
    service = np.r_[0.0, 2 * seg["length_km"].to_numpy(float)]
    Ds = D + service[None, :]
    work = service
    routes, info = solve_cvrp(Ds, work, capacity=shift_km, n_vehicles=n_trucks,
                             max_route=shift_km, time_limit_s=1)
    base = vw_sol._sector_baseline(seg, Ds, n_trucks)
    base_audit = vw_sol._audit_routes(base, Ds, n_segments, n_trucks, shift_km)
    opt_audit = vw_sol._audit_routes(routes, Ds, n_segments, n_trucks, shift_km,
                                    reported_unserved=info.get("unserved"))
    comparable = base_audit.feasible and opt_audit.feasible
    calibration = _calibration(
        "full_coverage_within_shift", float(comparable), 1.0, 0.0,
        f"Both plans must visit each segment exactly once within {shift_km:.0f} km shift. "
        f"Baseline: {vw_sol._audit_reason(base_audit)}. "
        f"Optimised: {vw_sol._audit_reason(opt_audit)}.",
    )
    # A skipped segment, duplicate, or over-limit route does not establish a
    # cheaper equivalent service. Abstention must fail the backtest gate rather
    # than substitute zero, and no heuristic plan is a proven oracle.
    base_km = float(sum(base_audit.lengths)) if base_audit.feasible else None
    opt_km = float(sum(opt_audit.lengths)) if opt_audit.feasible else None
    record = _record(
        "vegvesen_winter", "audited sector baseline vs CVRP winter route plan", "total_km_optimised",
        "km", "min", base_km, opt_km if comparable else None, None,
        base_km - opt_km if comparable else None, "baseline", calibration,
        ["Synthetic road points around the Molde depot, seeded lengths and priority.",
         "The legacy baseline-gap metric is avoidable baseline distance, not oracle regret. "
         "A negative gap indicates the candidate is worse and fails the test.",
         "No distance-saving comparison is allowed unless both routes meet the same service and shift requirements."],
    )
    record["scenario"] = {"n_segments": n_segments, "n_trucks": n_trucks, "shift_km": shift_km, "seed": 21}
    if not comparable:
        record["status"] = "abstain"
    else:
        record["status"] = "evaluated"
    return record


def backtest_vegvesen_winter() -> dict[str, Any]:
    # New, explicitly separate feasible benchmark. The original 260 km fixture
    # is not comparable: one fixed-district route is over shift. Retain it as a
    # mandatory adverse scenario; do not rewrite its null comparison as zero.
    record = _winter_benchmark(340.0)
    legacy = _winter_benchmark(260.0)
    record["legacy_scenario"] = legacy
    record["notes"].append(
        "340 km scenario is a separate synthetic benchmark under a different shift constraint; "
        "it is not comparable to prior 260 km results. Original 260 km audit is retained."
    )
    # The fixed legacy fixture has an overloaded baseline, and the engine
    # must abstain from any equivalent-service savings comparison under that
    # constraint. An unexpected non-abstention must fail CI.
    if legacy.get("status") != "abstain":
        record["calibration"]["passed"] = False
        record["calibration"]["detail"] += " Original 260 km adversary unexpectedly did not abstain."
    return record


def backtest_statsbygg() -> dict[str, Any]:
    b = syn.buildings(seed=8).copy()
    predicted = (b["area_m2"] * b["kwh_per_m2"] * b["retrofit_saving_pct"]).to_numpy(float)
    rng = np.random.default_rng(108)
    truth = predicted * np.clip(1.0 + rng.normal(0.0, 0.15, len(b)), 0.5, 1.5)
    cost = b["retrofit_cost_mnok"].to_numpy(float)
    pick = knapsack_select(predicted, cost, 120.0)
    oracle_pick = knapsack_select(truth, cost, 120.0)
    base_mask = np.zeros(len(b), bool)
    spent = 0.0
    for i in b["kwh_per_m2"].sort_values(ascending=False).index:
        if spent + cost[i] <= 120.0:
            base_mask[i] = True
            spent += cost[i]
    realized_chosen = float(truth[pick].sum()) / 1e6
    realized_oracle = float(truth[oracle_pick].sum()) / 1e6
    realized_base = float(truth[base_mask].sum()) / 1e6
    pred_chosen = float(predicted[pick].sum()) / 1e6
    ratio = realized_chosen / pred_chosen if pred_chosen > 0 else 0.0
    calibration = _calibration(
        "saving_ratio", ratio, 1.0, 0.15,
        f"realised winter saving {realized_chosen:.2f} GWh/yr vs predicted {pred_chosen:.2f} GWh/yr",
    )
    return _record(
        "statsbygg", "knapsack on predicted savings, paid on perturbed winter savings", "saving_gwh_optimised",
        "GWh/yr", "max", realized_base, realized_chosen, realized_oracle,
        max(0.0, realized_oracle - realized_chosen), "oracle", calibration,
        ["Synthetic building portfolio; truth is predicted savings with seeded +/-15% winter noise.",
         "Oracle uses the perturbed truth in the same knapsack."],
    )


def backtest_siemens() -> dict[str, Any]:
    df = syn.machine_sensors(hours=24 * 30, n_assets=6, seed=6, start=WINTER_START)
    signals = ["vibration_mm_s", "bearing_temp_c", "current_a"]
    s = health_scores(df, signals)
    s["thr_alarm"] = s["vibration_mm_s"] > 4.5
    leads_ml, leads_thr, leads_oracle, degrading = [], [], [], 0
    detected = 0
    for _, g in s.groupby("asset"):
        g = g.reset_index(drop=True)
        deg = g["true_degrading"].to_numpy(bool)
        if not deg.any():
            continue
        degrading += 1
        end = len(g) - 1
        ml = np.flatnonzero(g["alarm"].to_numpy(bool) & deg)
        th = np.flatnonzero(g["thr_alarm"].to_numpy(bool))
        first_deg = int(np.flatnonzero(deg)[0])
        leads_ml.append(end - int(ml[0]) if len(ml) else 0)
        leads_thr.append(end - int(th[0]) if len(th) else 0)
        leads_oracle.append(end - first_deg)
        if len(ml):
            detected += 1
    mean_ml = float(np.mean(leads_ml)) if leads_ml else 0.0
    mean_oracle = float(np.mean(leads_oracle)) if leads_oracle else 0.0
    detection_rate = detected / degrading if degrading else 0.0
    calibration = _calibration(
        "degrading_assets_detected", detection_rate, 1.0, 0.05,
        f"{detected} of {degrading} degrading synthetic assets alarmed before failure",
    )
    return _record(
        "siemens", "anomaly alarm vs earliest degradation timestamp on winter sensor history", "mean_lead_time_h_ml",
        "h", "max", float(np.mean(leads_thr)) if leads_thr else 0.0, mean_ml, mean_oracle,
        max(0.0, mean_oracle - mean_ml), "oracle", calibration,
        ["Synthetic machine sensors with two degrading assets.",
         "Oracle lead time starts at the first true degrading hour."],
    )


def backtest_grieg() -> dict[str, Any]:
    legs = syn.voyage_legs(n=8, seed=7)
    distance = legs["distance_nm"].to_numpy(float)
    window_h = legs["window_h"].to_numpy(float)
    r = speed_plan(distance, window_h, total_slack_h=6.0)
    base_fuel = float(r["base_fuel_t"].sum())
    opt_fuel = float(r["fuel_t"].sum())
    planned_h = float(np.sum(distance / r["speed_kn"]))
    allowed_h = float(window_h.sum() + 6.0)
    feasible = 1.0 if planned_h <= allowed_h + 1e-6 else 0.0
    calibration = _calibration(
        "schedule_feasible", feasible, 1.0, 0.0,
        f"planned voyage {planned_h:.2f} h within allowed {allowed_h:.2f} h",
    )
    return _record(
        "grieg", "speed LP on synthetic winter voyage legs", "fuel_opt_t",
        "t", "min", base_fuel, opt_fuel, opt_fuel, base_fuel - opt_fuel, "baseline", calibration,
        ["Synthetic voyage legs and cubic fuel law.",
         "Regret is the extra fuel the leg-by-leg baseline burns against the chosen plan."],
    )


def backtest_grieg_offshore() -> dict[str, Any]:
    rng = np.random.default_rng(3)
    n = 60
    scen = [synthetic_hs(24 * 10, mean_hs=float(rng.uniform(2.2, 3.4)),
                         seed=int(rng.integers(1e9)))["hs_m"].to_numpy(float) for _ in range(n)]
    policies = ("fast", "slow", "weather_aware")
    fuel = {p: np.array([go_sol._voyage(hs, p)["fuel_t"] for hs in scen], float) for p in policies}
    split = n // 2
    chosen = "weather_aware"
    saving_cal = float(fuel["fast"][:split].mean() - fuel[chosen][:split].mean())
    saving_eval = float(fuel["fast"][split:].mean() - fuel[chosen][split:].mean())
    ratio = saving_eval / saving_cal if abs(saving_cal) > 1e-9 else 0.0
    calibration = _calibration(
        "saving_holdout_ratio", ratio, 1.0, 0.35,
        f"fuel saving on held-out half {saving_eval:.2f} t vs first half {saving_cal:.2f} t",
    )
    oracle_eval = np.min(np.vstack([fuel[p][split:] for p in policies]), axis=0)
    regret = float(np.mean(fuel[chosen][split:] - oracle_eval))
    return _record(
        "grieg_offshore", "weather-aware speed policy vs fast/slow on 60 synthetic winters", "weather_aware_fuel_t_mean",
        "t / voyage", "min", float(fuel["fast"][split:].mean()), float(fuel[chosen][split:].mean()),
        float(np.mean(oracle_eval)), regret, "oracle", calibration,
        ["Synthetic North Sea winters and PSV wave bands.",
         "Split-half check: first 30 winters for the saving baseline, last 30 for held-out checking."],
    )


BACKTESTS: dict[str, Callable[[], dict[str, Any]]] = {
    "fusen": backtest_fusen,
    "fusen_install": backtest_fusen_install,
    "glitre": backtest_glitre,
    "glitre_choices": backtest_glitre_choices,
    "vegvesen": backtest_vegvesen,
    "vegvesen_winter": backtest_vegvesen_winter,
    "statsbygg": backtest_statsbygg,
    "siemens": backtest_siemens,
    "grieg": backtest_grieg,
    "grieg_offshore": backtest_grieg_offshore,
}


def backtest_one(name: str) -> dict[str, Any]:
    if name not in BACKTESTS:
        raise ValueError(f"unknown workflow {name!r}; choose from {', '.join(BACKTESTS)}")
    rec = BACKTESTS[name]()
    rec["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return rec


def backtest_all() -> list[dict[str, Any]]:
    return [backtest_one(name) for name in BACKTESTS]


def markdown_report(records: list[dict[str, Any]]) -> str:
    lines = [
        "# Last-winter backtests",
        "",
        "Method checks on seeded synthetic winter data. Not company evidence.",
        f"Window: {WINTER_START} to {WINTER_END}.",
        "",
        "| Workflow | Chosen | Regret vs reference | Calibration | Pass | Data |",
        "|---|---:|---|---|---|---|",
    ]
    for r in records:
        cal = r["calibration"]
        ref = r["regret_reference"]
        lines.append(
            f"| {r['workflow']} | {r['chosen_value']} {r['kpi']['unit']} | "
            f"{r['regret']} ({ref}) | {cal['metric']}={cal['value']} "
            f"(target {cal['target']} +/- {cal['tolerance']}) | "
            f"{'yes' if cal['passed'] else 'NO'} | synthetic |"
        )
    lines += ["", "Regret and calibration definitions live in `src/nbd/backtest.py`."]
    for r in records:
        if r.get("legacy_scenario"):
            legacy = r["legacy_scenario"]
            lines += ["", f"**Winter legacy scenario ({legacy['scenario']['shift_km']:.0f} km shift): "
                      f"{legacy['status']}.** {legacy['calibration']['detail']}",
                      "The 340 km benchmark has a different constraint; do not compare its numbers with 260 km results."]
    return "\n".join(lines) + "\n"


def write_report(records: list[dict[str, Any]]) -> Path:
    out = settings().out_dir / "evals"
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "window": {"label": "last winter", "start": WINTER_START, "end": WINTER_END},
        "data_source": "synthetic",
        "note": "Method backtest on seeded synthetic winter data; not a company result.",
        "workflows": {r["workflow"]: r for r in records},
    }
    (out / "backtest.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "backtest.md").write_text(markdown_report(records), encoding="utf-8")
    for r in records:
        (out / f"backtest_{r['workflow']}.json").write_text(
            json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    return out / "backtest.json"
