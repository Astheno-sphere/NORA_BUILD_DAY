"""Seeded, hourly synthetic storm experiments for comparing three toy policies.

All ice and water depths are expressed in mm of water equivalent. Each policy
sees the same weather and forecast errors in each trial. No dispatch guidance.
"""

import math
import random
from statistics import quantiles


def _weather(hours):
    # Compress one illustrative cold front into the chosen window.
    for hour in range(hours):
        phase = (hour + 0.5) / hours
        surface = 3.0 * math.cos(2 * math.pi * phase)
        precip = 0.65 if 0.18 <= phase < 0.46 else 0.18 if 0.46 <= phase < 0.76 else 0.0
        yield surface, precip


def _simulate(weather, forecasts, policy, dose, initial, area_factor):
    water = ice = 0.0
    salt = initial
    rows = []
    for hour, ((surface, precip), forecast) in enumerate(zip(weather, forecasts)):
        # Forecast for the next hour, held at current conditions at the boundary.
        next_precip = weather[min(hour + 1, len(weather) - 1)][1]
        exposed = water + ice + precip + next_precip > 0
        risk = forecast <= 0.0 and exposed
        if policy == "fixed":
            applied = dose if hour % 4 == 0 else 0.0
        elif policy == "preventive":
            applied = dose if risk and (hour == 0 or forecasts[hour - 1] > 0
                                        or hour % 4 == 0 or not rows[-1]["risk"]) else 0.0
        else:
            applied = max(0.0, dose - salt) if risk else 0.0

        salt += applied
        water += precip
        # Simplified equilibrium capacity. One mm on one square metre weighs
        # one kg. 0.06 is a scenario coefficient in °C per g/kg of dissolved salt.
        total = water + ice
        liquid = total if surface >= 0 else min(total, 0.06 * salt / -surface)
        ice = total - liquid
        runoff = max(0.0, liquid - 0.6)
        water = liquid - runoff
        # Carry away the well-mixed share of salt and a small traffic loss.
        washed = salt * (runoff / liquid) if liquid else 0.0
        lost = washed + 0.05 * (salt - washed)
        salt -= lost
        rows.append(dict(hour=hour, strategy=policy, surface_c=surface, forecast_c=forecast,
                         precipitation_mm=precip, water_mm=water, ice_mm=ice, runoff_mm=runoff,
                         salt_g_m2=salt, applied_g_m2=applied, loss_g_m2=lost, risk=risk))
    return rows, dict(strategy=policy,
                      salt_kg=area_factor * sum(r["applied_g_m2"] for r in rows),
                      loss_kg=area_factor * sum(r["loss_g_m2"] for r in rows),
                      ice_hours=sum(r["ice_mm"] > 1e-9 for r in rows),
                      peak_ice_mm=max(r["ice_mm"] for r in rows))


def storm(hours=24, seed=21, dose_g_m2=10.0, residual_g_m2=0.0, width_m=3.5,
          service_km=1.0, forecast_sigma_c=1.0, trials=20):
    """Trial zero provides the timeline and point metrics. Quantiles span all trials."""
    if (type(hours) is not int or not 1 <= hours <= 168 or type(seed) is not int
            or type(trials) is not int or not 1 <= trials <= 500):
        raise ValueError("hours 1..168, integer seed and trials 1..500 required")
    params = (dose_g_m2, residual_g_m2, width_m, service_km, forecast_sigma_c)
    if (any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 or x > 1e6 for x in params)
            or min(width_m, service_km) <= 0):
        raise ValueError("invalid storm input, check units and positive service dimensions")
    rng = random.Random(seed)
    weather = list(_weather(hours))
    ensemble = {key: [] for key in ("fixed", "preventive", "residual")}
    rows = []
    for trial in range(trials):
        forecasts = [weather[min(h + 1, hours - 1)][0] + rng.gauss(0, forecast_sigma_c)
                     for h in range(hours)]
        for policy, results in ensemble.items():
            trace, summary = _simulate(weather, forecasts, policy, dose_g_m2,
                                       residual_g_m2, width_m * service_km)
            if trial == 0:
                rows.extend(trace)
            results.append(summary)
    strategies = []
    for results in ensemble.values():
        summary = results[0].copy()
        for metric in ("ice_hours", "salt_kg"):
            values = [r[metric] for r in results]
            cuts = quantiles(values, n=10, method="inclusive") if trials > 1 else values
            summary[metric + "_p10"] = cuts[0]
            summary[metric + "_p90"] = cuts[-1]
        strategies.append(summary)
    return dict(rows=rows, strategies=strategies, seed=seed, hours=hours, trials=trials,
                forecast_sigma_c=forecast_sigma_c, dose_g_m2=dose_g_m2, residual_g_m2=residual_g_m2,
                width_m=width_m, service_km=service_km, assumptions=[
                    "Synthetic cold front. No field calibration, friction prediction or operational approval.",
                    "Hourly equilibrium proxy, 0.6 mm liquid retention, mixed runoff, 5% hourly salt loss after runoff.",
                    "Fixed doses every four hours. Preventive doses at wet freeze risk onset and four-hour clock ticks while at risk. Residual tops up to target at risk.",
                    "Timeline and point metrics use trial zero. P10/P90 vary only the next-hour temperature forecast, with perfect precipitation knowledge.",
                    "Salt totals cover newly added material. Losses can include initial residue. Ice hours count any modelled ice above numerical tolerance."
                ])
