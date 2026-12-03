"""Time-series forecasting: a seasonal-naive baseline and a gradient-boosted model.

Always report both. The baseline is what the company already has (or less); the gap
between the two is the value of the ML layer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor


def calendar_features(time: pd.Series) -> pd.DataFrame:
    t = pd.to_datetime(time)
    return pd.DataFrame({
        "hour": t.dt.hour, "dow": t.dt.dayofweek, "weekend": (t.dt.dayofweek >= 5).astype(int),
        "hour_sin": np.sin(2 * np.pi * t.dt.hour / 24), "hour_cos": np.cos(2 * np.pi * t.dt.hour / 24),
    }, index=time.index)


def seasonal_naive(y: pd.Series, season: int = 24 * 7, horizon: int = 24) -> np.ndarray:
    """Same hour last week. The honest baseline."""
    hist = y.to_numpy()
    return np.array([hist[len(hist) - season + (i % season)] for i in range(horizon)])


def mape(y_true, y_pred) -> float:
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    mask = np.abs(y_true) > 1e-6
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100)


def gbm_forecast(df: pd.DataFrame, target: str, exog: list[str] | None = None,
                 train_frac: float = 0.8, seed: int = 0) -> dict:
    """Fit on the first part, test on the rest. Lags of 24 h and 168 h plus calendar and exog."""
    d = df.copy().reset_index(drop=True)
    d["lag24"] = d[target].shift(24)
    d["lag168"] = d[target].shift(168)
    X = pd.concat([calendar_features(d["time"]), d[["lag24", "lag168"] + (exog or [])]], axis=1)
    ok = X.notna().all(axis=1)
    X, y, t = X[ok], d.loc[ok, target], d.loc[ok, "time"]
    cut = int(len(X) * train_frac)
    model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=seed)
    model.fit(X.iloc[:cut], y.iloc[:cut])
    pred = model.predict(X.iloc[cut:])
    base = d.loc[ok, "lag168"].iloc[cut:].to_numpy()  # seasonal naive on the same test window
    return {
        "time": t.iloc[cut:].to_numpy(), "actual": y.iloc[cut:].to_numpy(), "pred": pred, "baseline": base,
        "mape_model": mape(y.iloc[cut:], pred), "mape_baseline": mape(y.iloc[cut:], base), "model": model,
    }
