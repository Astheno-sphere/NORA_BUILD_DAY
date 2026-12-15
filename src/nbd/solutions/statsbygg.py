"""Statsbygg: which buildings to retrofit first under a fixed budget.

The usual rule is "worst kWh/m2 first". That ignores cost and size. A knapsack on
avoided kWh (or tCO2, or NOK) per krone gives a better portfolio for the same money.
"""

from __future__ import annotations

import numpy as np

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.optimise import knapsack_select
from ..provenance import data_input, input_label


def run(budget_mnok: float = 120.0, price_nok_per_kwh: float | None = None, grid_g_co2_per_kwh: float = 18.0,
        seed: int = 8) -> Result:
    price_rows = 0
    if price_nok_per_kwh is None:
        prices, src_p = live.spot_prices("2026-12-01", 14)
        price_nok_per_kwh = float(prices["nok_per_kwh"].mean())
        price_level, price_note, price_rows = src_p, "mean day-ahead price over 14 days", len(prices)
    else:
        price_level, src_p, price_note = "labelled", "parameter", "caller-supplied price"
    b = syn.buildings(seed=seed)
    b["kwh_year"] = b["area_m2"] * b["kwh_per_m2"]
    b["saving_kwh_year"] = b["kwh_year"] * b["retrofit_saving_pct"]
    cost = b["retrofit_cost_mnok"].to_numpy()

    pick = knapsack_select(b["saving_kwh_year"].to_numpy(), cost, budget_mnok)
    order = b["kwh_per_m2"].sort_values(ascending=False).index
    base = np.zeros(len(b), bool); spent = 0.0
    for i in order:
        if spent + cost[i] <= budget_mnok:
            base[i] = True; spent += cost[i]
    b["selected"] = pick; b["selected_worst_first"] = base
    s_opt, s_base = b.loc[pick, "saving_kwh_year"].sum(), b.loc[base, "saving_kwh_year"].sum()
    inputs = [
        data_input("buildings", "Building portfolio", "synthetic",
                   "seeded synthetic buildings (no Energimerke or metering connector)", len(b),
                   "area, year, use and retrofit cost are synthetic"),
        data_input("prices", "Electricity price", price_level,
                   "Nord Pool day-ahead via hvakosterstrommen.no" if src_p != "parameter" else "caller parameter",
                   price_rows, price_note),
    ]
    return Result(
        company="Statsbygg",
        problem="Prioritise energy retrofits across the portfolio for maximum effect per krone",
        approach=["Baseline: retrofit the worst kWh/m2 buildings first",
                  "ML (next step): predict savings per building from BIM, metering and weather-normalised use",
                  "Optimise: 0/1 knapsack MILP on avoided kWh under the budget"],
        kpis={"budget_mnok": budget_mnok,
              "saving_gwh_worst_first": s_base / 1e6, "saving_gwh_optimised": s_opt / 1e6,
              "uplift_pct": (s_opt / s_base - 1) * 100 if s_base else 0.0,
              "saving_mnok_per_year_optimised": s_opt * price_nok_per_kwh / 1e6,
              "co2_t_per_year_optimised": s_opt * grid_g_co2_per_kwh / 1e6},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=["Saving % per building is an input; in a pilot it comes from an energy model or past projects",
                     f"Electricity price {price_nok_per_kwh:.3f} NOK/kWh ({src_p}; {price_note})",
                     f"Grid factor {grid_g_co2_per_kwh} g CO2/kWh (Norwegian mix); use EU mix if they report that way"],
        pilot="20 buildings with metering + retrofit cost estimates -> ranked plan with the gap to the current plan",
        table=b,
    )
