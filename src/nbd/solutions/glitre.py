"""Glitre Nett: load forecasting and flexibility instead of grid reinforcement.

Hypothesis: long connection queues and peak-driven reinforcement cost. If you can
forecast the feeder peak and buy flexibility (batteries, EV charging, heat pumps) at
the right hours, a queued customer can connect before the cable is upgraded.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.forecast import gbm_forecast
from ..engines.optimise import battery_dispatch


def run(station: str = "drammen", days: int = 42, feeder_limit_kw: float | None = None,
        new_connection_kw: float = 150.0, flex_kwh: float = 600.0, flex_kw: float = 200.0) -> Result:
    temp, src_t = live.temperature(station, "2026-10-20", days)
    hours = len(temp)
    feeder = syn.building_load("2026-10-20", hours, base_kw=900, seed=11, temp=temp["air_temperature"].reset_index(drop=True))
    feeder["load_kw"] *= 1.0 + 0.15 * np.sin(np.arange(hours) / hours * np.pi)  # season trend
    fc = gbm_forecast(feeder, "load_kw", exog=["air_temperature"])

    # Headroom check: test window, add the queued customer, see where the limit binds.
    load_test = fc["actual"] + new_connection_kw
    limit = feeder_limit_kw or float(np.quantile(fc["actual"], 0.98) + 0.5 * new_connection_kw)
    over = np.clip(load_test - limit, 0, None)

    # Flexibility: flat energy price, heavy penalty on every kWh above the feeder limit.
    r = battery_dispatch(np.full(len(load_test), 0.5), load_test, None, cap_kwh=flex_kwh, p_kw=flex_kw,
                         allow_export=False, import_limit_kw=limit, over_limit_penalty=50.0)
    over_after = np.clip(r["grid_import"] - limit, 0, None)

    table = pd.DataFrame({"time": fc["time"], "actual_kw": fc["actual"], "forecast_kw": fc["pred"],
                          "naive_kw": fc["baseline"], "with_new_customer_kw": load_test,
                          "after_flex_kw": r["grid_import"], "limit_kw": limit})
    return Result(
        company="Glitre Nett",
        problem="Connect queued customers before reinforcement by forecasting peaks and dispatching flexibility",
        approach=["Baseline: same hour last week (seasonal naive)",
                  "ML: gradient boosting on lags + calendar + temperature (Frost)",
                  "Optimise: flexibility dispatch LP, overload above the feeder limit penalised"],
        kpis={"mape_naive_pct": fc["mape_baseline"], "mape_model_pct": fc["mape_model"],
              "feeder_limit_kw": limit, "hours_over_limit_before": int((over > 0).sum()),
              "hours_over_limit_after_flex": int((over_after > 1e-3).sum()),
              "energy_over_limit_before_kwh": float(over.sum()),
              "energy_over_limit_after_kwh": float(over_after.sum())},
        data_source=f"temperature:{src_t} load:synthetic",
        assumptions=[f"Queued customer {new_connection_kw} kW flat", f"Flex resource {flex_kwh} kWh / {flex_kw} kW",
                     "Limit is a placeholder: ask for the real thermal limit of one feeder"],
        pilot="One congested substation: 12 months of AMS + SCADA -> forecast, flex need curve, and a 'connect now with flex' offer",
        table=table,
    )
