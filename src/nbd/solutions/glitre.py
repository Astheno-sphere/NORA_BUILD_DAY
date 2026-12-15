"""Glitre Nett: load forecasting and flexibility instead of grid reinforcement.

Hypothesis: long connection queues and peak-driven reinforcement cost. If you can
forecast the feeder peak and buy flexibility (batteries, EV charging, heat pumps) at
the right hours, a queued customer can connect before the cable is upgraded.

Closed loop (absorbed 2026-12-04, Qwen packet via Nordlys, branch absorb/qwen-v1):
the flex plan is decided on the forecast and paid on the truth. v1 dispatched on
fc["actual"] (oracle in disguise); the value ladder below reports NOK regret vs
perfect foresight, not just MAPE. KPIs from v1 are kept for compatibility, but
"after_flex" now means the closed-loop realised import, so numbers will move.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.forecast import gbm_forecast
from ..engines.optimise import battery_dispatch
from ..engines.regret import Loop, ladder, decompose, execute_dispatch, soc_check
from ..provenance import data_input, input_label

VOLL_NOK_PER_KWH = 50.0   # placeholder penalty above the feeder limit; ask Glitre for the real KILE rate
FLAT_PRICE = 0.5          # NOK/kWh, as in v1


def run(station: str = "drammen", days: int = 42, feeder_limit_kw: float | None = None,
        new_connection_kw: float = 150.0, flex_kwh: float = 600.0, flex_kw: float = 200.0) -> Result:
    temp, src_t = live.temperature(station, "2026-10-20", days)
    prices, src_p = live.spot_prices("2026-10-20", days)
    hours = len(temp)
    feeder = syn.building_load("2026-10-20", hours, base_kw=900, seed=11, temp=temp["air_temperature"].reset_index(drop=True))
    feeder["load_kw"] *= 1.0 + 0.15 * np.sin(np.arange(hours) / hours * np.pi)  # season trend
    fc = gbm_forecast(feeder, "load_kw", exog=["air_temperature"])
    # The forecast returns the held-out test window only; align prices by timestamp.
    price_series = pd.Series(prices["nok_per_kwh"].to_numpy(float), index=pd.to_datetime(prices["time"]))
    price_series = price_series[~price_series.index.duplicated(keep="first")]
    price = price_series.reindex(pd.DatetimeIndex(pd.to_datetime(fc["time"]))).ffill().bfill().to_numpy(float)
    if len(price) != len(fc["time"]) or not np.isfinite(price).all():
        price = np.full(len(fc["time"]), FLAT_PRICE)
        src_p = "synthetic"

    # Headroom check: test window, add the queued customer, see where the limit binds.
    load_test = fc["actual"] + new_connection_kw
    limit = feeder_limit_kw or float(np.quantile(fc["actual"], 0.98) + 0.5 * new_connection_kw)
    over = np.clip(load_test - limit, 0, None)

    # Closed loop: plan on a forecast, pay on the truth. Oracle/naive/persistence
    # rungs make the prize and the model's capture share explicit in NOK.
    truth = np.asarray(load_test, float)
    forecasts = {
        "model": np.asarray(fc["pred"], float) + new_connection_kw,
        "naive": np.asarray(fc["baseline"], float) + new_connection_kw,
        "persistence": np.r_[truth[0], truth[:-1]],
    }

    def decide(f):
        return battery_dispatch(price[:len(f)], f, None,
                                cap_kwh=flex_kwh, p_kw=flex_kw, allow_export=False,
                                import_limit_kw=limit, over_limit_penalty=VOLL_NOK_PER_KWH)

    def execute(plan, t):
        return execute_dispatch(plan, t, limit, VOLL_NOK_PER_KWH, price[:len(t)])

    loop = Loop(truth, forecasts, decide, execute)
    lad = ladder(loop)
    dec = decompose(loop, "model", limit)
    model_plan = decide(forecasts["model"])
    viol = soc_check(model_plan, flex_kwh)
    realised = execute(model_plan, truth)
    over_after = realised["over_kw"]

    regret_sorted = np.sort(dec["regret"].to_numpy())[::-1]
    total_regret = float(regret_sorted.sum())
    top8_share = float(regret_sorted[:8].sum() / total_regret) if total_regret > 0 else 0.0

    table = pd.DataFrame({"time": fc["time"], "actual_kw": fc["actual"], "forecast_kw": fc["pred"],
                          "naive_kw": fc["baseline"], "with_new_customer_kw": load_test,
                          "after_flex_kw": realised["import_kw"], "limit_kw": limit,
                          "price_nok_per_kwh": price,
                          "regret_nok": dec["regret"].to_numpy()})
    inputs = [
        data_input("temperature", "Air temperature", src_t, "met.no Frost hourly observations", len(temp),
                   f"station {station}, {days} days from 2026-10-20"),
        data_input("prices", "Day-ahead spot prices", src_p,
                   "Nord Pool day-ahead via hvakosterstrommen.no", len(prices),
                   f"{days} days from 2026-10-20; used in the closed-loop cost"),
        data_input("load", "Feeder load", "synthetic", "seeded synthetic building_load driven by the temperature series", hours,
                   "900 kW base plus a seasonal trend; AMS/SCADA data is not connected"),
    ]
    return Result(
        company="Glitre Nett",
        problem="Connect queued customers before reinforcement by forecasting peaks and dispatching flexibility",
        approach=["Baseline: same hour last week (seasonal naive)",
                  "ML: gradient boosting on lags + calendar + temperature (Frost)",
                  "Optimise: flexibility dispatch LP, overload above the feeder limit penalised",
                  "Closed loop: plan on the forecast, pay on the truth; value ladder in NOK (oracle/model/naive/persistence), regret decomposed by hour"],
        kpis={"mape_naive_pct": fc["mape_baseline"], "mape_model_pct": fc["mape_model"],
              "feeder_limit_kw": limit, "hours_over_limit_before": int((over > 0).sum()),
              "hours_over_limit_after_flex": int((over_after > 1e-3).sum()),
              "energy_over_limit_before_kwh": float(over.sum()),
              "energy_over_limit_after_kwh": float(over_after.sum()),
              "cost_oracle_nok": float(lad.loc["oracle", "cost"]),
              "cost_model_nok": float(lad.loc["model", "cost"]),
              "cost_naive_nok": float(lad.loc["naive", "cost"]),
              "regret_model_nok": float(lad.loc["model", "regret_vs_oracle"]),
              "capture_share_model": float(lad.loc["model", "capture_share"]),
              "regret_top8_share": top8_share,
              "hours_with_regret": int((dec["regret"] > 1e-9).sum()),
              "soc_violations": len(viol)},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=[f"Queued customer {new_connection_kw} kW flat", f"Flex resource {flex_kwh} kWh / {flex_kw} kW",
                     "Limit is a placeholder: ask for the real thermal limit of one feeder",
                     f"Overload penalty (VOLL proxy) {VOLL_NOK_PER_KWH} NOK/kWh placeholder: ask for the real KILE rate",
                     f"Closed-loop costs use day-ahead prices ({src_p} when available) and no-export dispatch"],
        pilot="One congested substation: 12 months of AMS + SCADA -> forecast, flex need curve, and a 'connect now with flex' offer",
        table=table,
    )
