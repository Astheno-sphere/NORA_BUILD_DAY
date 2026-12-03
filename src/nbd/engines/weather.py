"""Weather inside the decision, not on top of it.

- synthetic_hs: AR(1) log wave-height series with storms (test data only, never a metocean model;
  same idea as offsim.weather.years.synthetic_years). Real data: NORA3 hindcast via the fetch-data
  workflow, or metocean-api on a laptop.
- weather_windows: contiguous periods with Hs below a limit for at least N hours (the function
  offsim declares but has not built).
- psv_effect: vendored, sourced PSV bands (Gribkovskaia 2022).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..vendor.offsim.operability import PSV_HS_BANDS, SRC_PSV, psv_effect  # noqa: F401


def synthetic_hs(hours: int = 24 * 30, mean_hs: float = 2.6, season: str = "DJF", seed: int = 0) -> pd.DataFrame:
    """Hourly Hs (m) and wind (m/s). North Sea winter around 2.5-3.5 m mean; summer around 1.3 m."""
    rng = np.random.default_rng(seed)
    if season in ("JJA", "summer"):
        mean_hs = min(mean_hs, 1.4)
    mu, phi, sigma = np.log(mean_hs) - 0.08, 0.97, 0.09
    x = np.empty(hours); x[0] = mu
    for t in range(1, hours):
        x[t] = mu + phi * (x[t - 1] - mu) + sigma * rng.standard_normal()
    storms = np.zeros(hours)
    for s in rng.choice(hours, size=max(1, hours // 240), replace=False):
        L = int(rng.integers(12, 48)); amp = rng.uniform(0.4, 0.9)
        storms[s:s + L] += amp * np.sin(np.linspace(0, np.pi, min(L, hours - s)))
    hs = np.exp(x + storms)
    wind = 4.0 + 3.2 * hs + rng.normal(0, 1.2, hours)
    return pd.DataFrame({"t_h": np.arange(hours), "hs_m": hs, "wind_ms": np.clip(wind, 0, None)})


def weather_windows(hs: np.ndarray, limit_hs: float, min_hours: int) -> list[tuple[int, int]]:
    """[(start_h, end_h_exclusive)] where hs < limit for at least min_hours."""
    ok = np.asarray(hs) < limit_hs
    out, start = [], None
    for t, flag in enumerate(np.append(ok, False)):
        if flag and start is None:
            start = t
        elif not flag and start is not None:
            if t - start >= min_hours:
                out.append((start, t))
            start = None
    return out


def wait_for_window(hs: np.ndarray, t0: int, limit_hs: float, need_h: int) -> int:
    """Hours to wait from t0 until a window of need_h hours below limit starts (len(hs) if none)."""
    for s, e in weather_windows(hs[t0:], limit_hs, need_h):
        return s
    return len(hs) - t0
