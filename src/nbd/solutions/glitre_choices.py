"""Glitre Nett: simulate the choice for a congested feeder (reinforce, battery, flex contract, wait).

The real decision a grid operator faces is not "can we forecast" but "which option, given that
winters, load growth and new connections are uncertain". Each option is run on the SAME scenarios
(common random numbers), so the cost difference between options comes with a confidence interval.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.ensemble import run_ensemble
from ..engines.optimise import battery_dispatch
from ..provenance import data_input, input_label

HOURS = 24 * 7                     # one design winter week per scenario
WEEKS_AT_RISK = 8                  # cold weeks per year where the feeder can overload
WEATHER_START = "2026-01-12"       # observed Frost week used as the winter shape
WEATHER_STATION = "drammen"        # SN26990, the same station as the glitre workflow


def _annuity(capex_mnok: float, years: int, rate: float = 0.04) -> float:
    return capex_mnok * rate / (1 - (1 + rate) ** -years)


def _scenarios(n: int, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        out.append({
            "seed": int(rng.integers(1e9)),
            "cold_shift_c": float(rng.normal(-6, 4)),          # how cold the design week is
            "growth": float(rng.uniform(1.00, 1.12)),          # EV + heat pump growth over the horizon
            "new_kw": float(rng.choice([0, 150, 300, 450])),   # queued connection that lands
        })
    return out


def _week(sc: dict, base_kw: float, base_temp: np.ndarray | None = None,
          start: str = "2027-01-11") -> np.ndarray:
    if base_temp is not None:
        # Keep the observed Frost hourly shape and set the scenario week mean to the cold draw.
        values = base_temp - float(np.mean(base_temp)) + sc["cold_shift_c"]
        temp = pd.Series(values, dtype=float)
    else:
        temp = syn.temperature(start, HOURS, seed=sc["seed"] % 10_000,
                               mean_c=sc["cold_shift_c"])["air_temperature"]
    load = syn.building_load(start, HOURS, base_kw=base_kw, seed=sc["seed"] % 9_999,
                             temp=temp)["load_kw"].to_numpy()
    return load * sc["growth"] + sc["new_kw"]


def run(n_scenarios: int = 60, limit_kw: float = 1250.0, base_kw: float = 900.0, voll_nok_per_kwh: float = 60.0,
        reinforce_mnok: float = 14.0, battery_mnok: float = 5.5, battery_kwh: float = 1200.0, battery_kw: float = 400.0,
        flex_kw: float = 300.0, flex_nok_per_kw_year: float = 700.0, flex_activation_nok_per_kwh: float = 4.0,
        seed: int = 42) -> Result:
    scen = _scenarios(n_scenarios, seed)
    yearly = WEEKS_AT_RISK  # scale one design week to a year of exposure
    weather, src_w = live.temperature(WEATHER_STATION, WEATHER_START, 7)
    base_temp = None
    if src_w in ("live", "cache") and len(weather) >= HOURS:
        candidate = pd.to_numeric(weather["air_temperature"], errors="coerce").to_numpy(float)[:HOURS]
        if np.isfinite(candidate).all():
            base_temp = candidate
            weather_src = src_w
        else:
            weather_src = "synthetic"
    else:
        weather_src = "synthetic"
    prices, src_p = live.spot_prices("2026-01-12", 7)
    batt_price = prices["nok_per_kwh"].to_numpy()
    if len(batt_price) != HOURS:
        batt_price = np.full(HOURS, 0.5)
        src_p = "synthetic"

    def over_cost(over_kwh_week: float) -> float:
        return over_kwh_week * yearly * voll_nok_per_kwh / 1e6

    def do_nothing(sc):
        over = np.clip(_week(sc, base_kw, base_temp) - limit_kw, 0, None).sum()
        return {"cost_mnok_year": over_cost(over), "overload_mwh_year": over * yearly / 1e3}

    def reinforce(sc):
        return {"cost_mnok_year": _annuity(reinforce_mnok, 40), "overload_mwh_year": 0.0}

    def battery(sc):
        load = _week(sc, base_kw, base_temp)
        r = battery_dispatch(batt_price, load, None, cap_kwh=battery_kwh, p_kw=battery_kw,
                             allow_export=False, import_limit_kw=limit_kw, over_limit_penalty=voll_nok_per_kwh)
        over = float(np.clip(r["grid_import"] - limit_kw, 0, None).sum())
        return {"cost_mnok_year": _annuity(battery_mnok, 15) + over_cost(over), "overload_mwh_year": over * yearly / 1e3}

    def flex(sc):
        over = np.clip(_week(sc, base_kw, base_temp) - limit_kw, 0, None)
        shaved = np.minimum(over, flex_kw)
        rest = float((over - shaved).sum())
        cost = flex_kw * flex_nok_per_kw_year / 1e6 + shaved.sum() * yearly * flex_activation_nok_per_kwh / 1e6
        return {"cost_mnok_year": cost + over_cost(rest), "overload_mwh_year": rest * yearly / 1e3}

    ens = run_ensemble({"do_nothing": do_nothing, "reinforce": reinforce, "battery": battery, "flex": flex}, scen)
    s = ens.summary()
    mean_cost = s[("cost_mnok_year", "mean")]
    best = mean_cost.idxmin()
    runner = mean_cost.drop(best).idxmin()
    cmp = ens.compare(best, runner, "cost_mnok_year")
    table = s.copy()
    table.columns = [f"{a}_{b}" for a, b in table.columns]
    table = table.reset_index()
    kpis = {f"{o}_cost_mnok_year": float(mean_cost[o]) for o in mean_cost.index}
    kpis.update({f"{o}_overload_mwh_p90": float(s.loc[o, ("overload_mwh_year", "p90")]) for o in s.index})
    kpis.update({"best_minus_runner_up_mnok": cmp.mean_diff, "ci_low": cmp.ci_low, "ci_high": cmp.ci_high,
                 "best_wins_share": cmp.p_a_better})
    inputs = [
        data_input("prices", "Day-ahead spot prices", src_p,
                   "Nord Pool day-ahead via hvakosterstrommen.no", len(prices),
                   "reference winter week from 2026-01-12; used for battery arbitrage"),
        data_input("load", "Feeder load scenarios", "synthetic",
                   "seeded synthetic load with cold-week, growth and new-connection draws", n_scenarios * HOURS,
                   "no AMS/SCADA connector"),
        data_input("weather", "Winter temperature scenarios", weather_src,
                   (f"met.no Frost hourly observations, {WEATHER_STATION} (SN26990), week {WEATHER_START}; "
                    f"each scenario adds its own cold shift")
                   if base_temp is not None else "seeded synthetic temperature for each design week",
                   len(base_temp) if base_temp is not None else n_scenarios * HOURS,
                   "observed Frost week reused across scenarios with a seeded cold shift"
                   if base_temp is not None else "Frost key or cache unavailable; scenario weather is synthetic"),
    ]
    return Result(
        company="Glitre Nett (choices)",
        problem="Which option for a congested feeder: reinforce, battery, flexibility contract or wait?",
        approach=["Baseline: do nothing and curtail; deterministic 'reinforce when forecast peak > limit' rule",
                  "Simulate: Monte Carlo over cold winters, load growth and new connections (common random numbers)",
                  "Optimise inside each run: battery dispatch LP against the limit; compare options with paired 95 % CI"],
        kpis=kpis,
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=[f"Best option here: {best}. {cmp.text()}",
                     f"Value of lost load {voll_nok_per_kwh} NOK/kWh (placeholder for KILE rates)",
                     f"{WEEKS_AT_RISK} at-risk weeks per year; reinforcement 40 y, battery 15 y, 4 % rate",
                     f"Battery arbitrage prices are day-ahead hourly prices for 2026-01-12..18 ({src_p} when available)",
                     (f"Winter temperature shapes come from Frost Drammen week {WEATHER_START} ({weather_src}); "
                      "load and cost assumptions remain synthetic" if base_temp is not None else
                      "Load, weather and cost assumptions are placeholders: the value is the method; the ranking changes with their numbers")],
        pilot="One feeder in the queue: their limit, costs, KILE rates and 3 winters of AMS -> the same ensemble with real inputs",
        table=table,
    )
