"""Temporal independence checks for fixed-history calibration and lagged forecasts."""
import os

os.environ["NBD_OFFLINE"] = "1"

import numpy as np

from nbd import backtest


def test_test_outcomes_do_not_tune_feeder_limit_or_calibration():
    load = backtest._glitre_load(backtest.WINTER_START, 2, 11)
    forecast, limit, residuals = backtest._glitre_forecast_and_calibration(load)
    changed = load.copy()
    changed.loc[changed.index[-168:], "load_kw"] += 500.
    changed_forecast, changed_limit, changed_residuals = backtest._glitre_forecast_and_calibration(changed)
    assert len(residuals) == 4 * 168
    assert limit == changed_limit
    np.testing.assert_allclose(residuals, changed_residuals)
    # First day predictions cannot access any of the changed holdout loads.
    np.testing.assert_allclose(forecast["pred"][:24], changed_forecast["pred"][:24])
    # Same-hour-last-week baseline remains fixed throughout this entire week.
    np.testing.assert_allclose(forecast["baseline"], changed_forecast["baseline"])
