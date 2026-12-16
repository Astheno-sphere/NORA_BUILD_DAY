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


def run(lat: float = 59.91, lon: float = 10.75, kwp: float = 400.0, cap_kwh: float = 400.0,
        p_kw: float = 200.0, peak_tariff_nok_per_kw: float = 90.0, days: int = 14) -> Result:
    pv, src_pv = live.pv_production(lat, lon, kwp, start="2023-06-01", days=days)
    prices, src_p = live.spot_prices("2026-06-01", days)
    hours = min(len(pv), len(prices))
    pv = pv.iloc[:hours].reset_index(drop=True)
    price = prices["nok_per_kwh"].to_numpy()[:hours]
    load = syn.building_load("2026-06-01", hours, base_kw=260, temp=pd.Series(np.full(hours, 16.0)))
    # Price window is 14 days; tariff is per month, so scale it to the window.
    tariff = peak_tariff_nok_per_kw * days / 30
    r = battery_dispatch(price, load["load_kw"].to_numpy(), pv["pv_kwh"].to_numpy(),
                         cap_kwh=cap_kwh, p_kw=p_kw, peak_tariff_nok_per_kw=tariff)
    saving = r["base_cost"] - r["cost"]
    table = pd.DataFrame({"time": load["time"], "price": price, "load_kw": load["load_kw"], "pv_kw": pv["pv_kwh"],
                          "charge": r["charge"], "discharge": r["discharge"], "soc": r["soc"],
                          "grid_import": r["grid_import"], "grid_export": r["grid_export"]})
    inputs = [
        data_input("pv", "Rooftop PV output", src_pv, "EU JRC PVGIS v5.3 hourly series", len(pv),
                   f"{kwp:g} kWp at {lat:g}, {lon:g}; {days} days from 2023-06-01"),
        data_input("prices", "Day-ahead spot prices", src_p,
                   "Nord Pool day-ahead via hvakosterstrommen.no", len(prices),
                   f"{days} days from 2026-06-01"),
        data_input("load", "Building load", "synthetic", "seeded synthetic building_load (meter data not connected)", hours,
                   "260 kW base with a 16 C constant temperature assumption"),
    ]
    return Result(
        company="Solenergi FUSen",
        problem="Size and dispatch a battery next to rooftop PV so the business case closes",
        approach=["Baseline: PV only, no battery (what the customer has today)",
                  "Forecast layer: PV from PVGIS / weather, load from meter history (see Glitre module)",
                  "Optimise: LP dispatch on HiGHS: energy arbitrage + monthly peak shaving, SoC cycle-neutral"],
        kpis={"cost_without_battery_nok": r["base_cost"], "cost_with_battery_nok": r["cost"],
              "saving_nok_window": saving, "saving_nok_per_year_est": saving * 365 / days,
              "peak_before_kw": r["base_peak_kw"], "peak_after_kw": r["peak_kw"]},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=[f"{kwp} kWp, {cap_kwh} kWh / {p_kw} kW battery, round-trip {0.92**2:.0%}",
                     f"Peak tariff {peak_tariff_nok_per_kw} NOK/kW/month", "Export paid at 90 % of spot",
                     "Building load is a synthetic profile (16 C constant); connect meter data in a pilot",
                     "Annualised from a summer window: winter has less PV but higher peaks; run both"],
        pilot="Two weeks of 15-min AMS data + tariff sheet for 3 customer sites -> sizing curve (kWh vs NPV) per site",
        table=table,
    )
