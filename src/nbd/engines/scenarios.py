"""Post-run scenario analysis. These conditional results never change workflow gates."""
from __future__ import annotations

import numpy as np


def portfolio(rows, effect, spread, seed, draws=2000):
    """Compare fixed selections under the same uncertain intervention effect per draw.

    A common shock models transfer uncertainty shared across the portfolio. Independent
    segment variation adds heterogeneity. Equal weights are assumptions, not estimates.
    """
    def selected(column):
        return np.array([str(r[column]).lower() in {"true", "1", "1.0"} for r in rows])

    risk = np.array([float(r["eb_risk_5y"]) for r in rows])
    chosen, baseline = selected("selected"), selected("selected_blackspot")
    rng = np.random.default_rng(seed)
    common = rng.uniform(-spread, spread, size=draws)
    a, b = np.zeros(draws), np.zeros(draws)
    for value, include, reference in zip(risk, chosen, baseline):
        if not include and not reference:
            continue
        local = rng.uniform(-spread, spread, size=draws)
        avoided = value * np.clip(effect + (common + local) / 2, 0, 1)
        if include:
            a += avoided
        if reference:
            b += avoided
    summaries = []
    for name, values in (("Optimised", a), ("Blackspot", b), ("Paired difference", a - b)):
        low, middle, high = np.quantile(values, [.1, .5, .9])
        summaries.append(dict(portfolio=name, p10=float(low), p50=float(middle), p90=float(high)))
    return dict(rows=summaries, draws=draws, seed=seed, effect=effect, spread=spread,
                share_strictly_better=float(np.mean(a > b)), share_tied=float(np.mean(a == b)))


def sizing(rows, params):
    """Re-solve the same hourly series for each capacity and power combination."""
    from calendar import monthrange
    from datetime import date
    from .optimise import battery_dispatch
    start = date.fromisoformat(params["start"])
    month_days = monthrange(start.year, start.month)[1]

    def series(key):
        return np.array([float(row[key]) for row in rows])

    price, demand, pv = map(series, ("price", "load_kw", "pv_kw"))
    cells = []
    for capacity in sorted({float(params["cap_kwh"]), 200., 400., 800.}):
        for power in sorted({float(params["p_kw"]), 100., 200., 400.}):
            if not capacity or not power:
                continue
            dispatch = battery_dispatch(price, demand, pv, cap_kwh=capacity, p_kw=power,
                                        eta=params["eta"],
                                        peak_tariff_nok_per_kw=params["peak_tariff_nok_per_kw"] *
                                        params["days"] / month_days)
            wear = float(np.sum(dispatch["discharge"])) * params["wear_nok_per_kwh"]
            cells.append(dict(kwh=capacity, kw=power,
                              net_nok=float(dispatch["base_cost"] - dispatch["cost"] - wear),
                              peak_kw=float(dispatch["peak_kw"]), wear_nok=wear))
    return cells
