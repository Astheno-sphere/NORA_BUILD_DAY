"""FUSen: rooftop PV + battery on a commercial building.

Hypothesis of their problem: customers ask "does a battery pay off next to my PV?".
Value comes from two places: shifting energy to dear hours, and cutting the monthly
power peak that drives the grid tariff (effektledd).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.optimise import battery_dispatch
from ..provenance import data_input, input_label


def _aligned(frame, field, index):
    stamps = pd.DatetimeIndex(frame["time"])
    if stamps.tz is None or stamps.has_duplicates or not stamps.sort_values().equals(index):
        raise ValueError(f"{field}: expected one observation per requested Oslo hour")
    series = frame.set_index("time")[field].reindex(index).astype(float)
    if not np.isfinite(series).all():
        raise ValueError(f"{field}: missing or non-finite observations")
    return series.to_numpy()


def lifecycle(annual_benefits, capex_nok, opex_nok, discount_rate, replacements=None):
    """Discount independent full-year benefit scenarios. No short-window scaling."""
    benefits = np.asarray(annual_benefits, dtype=float)
    costs = np.zeros_like(benefits) if replacements is None else np.asarray(replacements, dtype=float)
    if (benefits.ndim != 1 or not benefits.size or costs.shape != benefits.shape
            or not np.isfinite(benefits).all() or not np.isfinite(costs).all()
            or not np.isfinite([capex_nok, opex_nok, discount_rate]).all()
            or min(capex_nok, opex_nok, discount_rate, costs.min()) < 0):
        raise ValueError("Invalid annual cash flow assumptions")
    years = np.arange(1, benefits.size + 1)
    cash = benefits - opex_nok - costs
    discounted = cash / (1.0 + discount_rate) ** years
    return pd.DataFrame({"year": years, "net_cash_nok": cash, "discounted_nok": discounted,
                         "cumulative_npv_nok": discounted.cumsum() - capex_nok})


def run(lat: float = 59.91, lon: float = 10.75, kwp: float = 400.0, cap_kwh: float = 400.0,
        p_kw: float = 200.0, peak_tariff_nok_per_kw: float = 90.0, days: int = 14,
        start: str = "2023-06-01", wear_nok_per_kwh: float = 0.0, eta: float = 0.92) -> Result:
    params = [kwp, cap_kwh, p_kw, peak_tariff_nok_per_kw, wear_nok_per_kwh]
    if (not np.isfinite(params).all() or min(params) < 0 or not 0 < eta <= 1
            or not isinstance(days, int) or not 1 <= days <= 31):
        raise ValueError("Invalid battery parameters or window length")
    begin = pd.Timestamp(start, tz="Europe/Oslo")
    if begin != begin.normalize() or begin.day + days - 1 > begin.days_in_month:
        raise ValueError("Use a midnight start within one tariff month")
    end = begin + pd.DateOffset(days=days)
    index = pd.date_range(begin, end, freq="h", inclusive="left")
    hours = len(index)
    utc_start = begin.tz_convert("UTC").isoformat()
    start = begin.date().isoformat()
    pv, src_pv = live.pv_production(lat, lon, kwp, year=begin.year, start=start,
                                    days=(hours + 23) // 24)
    prices, src_p = live.spot_prices(start, days)
    if src_pv == "synthetic":
        pv = syn.pv_production(utc_start, hours, kwp, lat)
    if src_p == "synthetic":
        prices = syn.spot_prices(utc_start, hours)
    load = syn.building_load(utc_start, hours, base_kw=260, temp=pd.Series(np.full(hours, 16.0)))
    generation = _aligned(pv[pv["time"] < end], "pv_kwh", index)
    demand = _aligned(load, "load_kw", index)
    spot = _aligned(prices, "nok_per_kwh", index)
    # An import price below the export price makes the unbounded grid LP arbitrage.
    price = np.maximum(spot, 0.0)
    tariff = peak_tariff_nok_per_kw * days / begin.days_in_month
    r = battery_dispatch(price, demand, generation, cap_kwh=cap_kwh, p_kw=p_kw, eta=eta,
                         peak_tariff_nok_per_kw=tariff)
    saving = r["base_cost"] - r["cost"]
    peak = float(r["grid_import"].max())
    reduction = r["base_peak_kw"] - peak
    discharged = float(r["discharge"].sum())
    wear = discharged * wear_nok_per_kwh
    table = pd.DataFrame({"time": index, "price": price, "spot_raw": spot, "load_kw": demand,
                          "pv_kw": generation, "baseline_import_kw": np.maximum(demand-generation, 0),
                          "wear_nok": r["discharge"] * wear_nok_per_kwh,
                          "charge": r["charge"], "discharge": r["discharge"], "soc": r["soc"],
                          "grid_import": r["grid_import"], "grid_export": r["grid_export"]})
    inputs = [
        data_input("pv", "Rooftop PV output", src_pv, "EU JRC PVGIS v5.3 hourly series", hours,
                   f"{kwp:g} kWp at {lat:g}, {lon:g}; {days} days from {start}"),
        data_input("prices", "Day-ahead spot prices", src_p,
                   "Nord Pool day-ahead via hvakosterstrommen.no", len(prices),
                   f"{days} days from {start}"),
        data_input("load", "Building load", "synthetic", "seeded synthetic building_load (meter data not connected)", hours,
                   "260 kW base with a 16 C constant temperature assumption"),
    ]
    return Result(
        company="Solenergi FUSen",
        problem="Compare modelled battery dispatch against PV alone over a matched hourly window",
        approach=["Baseline: PV only, no battery (what the customer has today)",
                  "Aligned Oslo hours with synthetic building demand and perfect foresight",
                  "Optimise: LP dispatch on HiGHS: energy arbitrage + monthly peak shaving, terminal SoC at least initial SoC"],
        kpis={"cost_without_battery_nok": r["base_cost"], "cost_with_battery_nok": r["cost"],
              "saving_nok_window": saving, "net_saving_nok_window": saving - wear,
              "peak_reduction_kw": reduction, "peak_saving_nok": reduction * tariff,
              "energy_saving_nok": saving - reduction * tariff, "discharged_kwh": discharged,
              "wear_cost_nok": wear, "equivalent_full_cycles": discharged / (eta * cap_kwh) if cap_kwh else 0.,
              "negative_spot_hours": int((spot < 0).sum()), "window_hours": hours,
              "peak_before_kw": r["base_peak_kw"], "peak_after_kw": peak},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=[f"{kwp} kWp, {cap_kwh} kWh / {p_kw} kW battery, round-trip {eta**2:.0%}",
                     f"Peak tariff {peak_tariff_nok_per_kw} NOK/kW/month", "Export paid at 90 % of spot",
                     "Building load is a synthetic profile (16 C constant); connect meter data in a pilot",
                     "Window only. Monthly peak tariff prorated by calendar days. No annual extrapolation.",
                     "Negative spot prices floored to zero for both flows. Original prices retained in spot_raw.",
                     f"Wear at {wear_nok_per_kwh:g} NOK per discharged kWh assessed after dispatch. Excludes CAPEX."],
        pilot="Two weeks of 15-min AMS data + tariff sheet for 3 customer sites -> sizing curve (kWh vs NPV) per site",
        table=table,
    )

