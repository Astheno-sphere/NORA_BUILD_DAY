"""Seeded synthetic data shaped like the real Norwegian sources.

Used when there is no network and no cache. Every generator is deterministic for a
given seed, so a demo gives the same numbers twice in front of a company.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def hourly_index(start: str, hours: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=hours, freq="h", tz="UTC").tz_convert("Europe/Oslo")


def spot_prices(start: str = "2026-12-01", hours: int = 24 * 14, seed: int = 1) -> pd.DataFrame:
    """NOK/kWh with morning and evening peaks, weekday premium and noise."""
    rng = np.random.default_rng(seed)
    idx = hourly_index(start, hours)
    h, dow = idx.hour.to_numpy(), idx.dayofweek.to_numpy()
    peak = 0.35 * np.exp(-((h - 8) ** 2) / 4) + 0.45 * np.exp(-((h - 18) ** 2) / 5)
    weekday = np.where(dow < 5, 0.10, -0.05)
    regime = np.repeat(rng.normal(0, 0.15, hours // 24 + 1), 24)[:hours]
    price = 0.85 + peak + weekday + regime + rng.normal(0, 0.04, hours)
    return pd.DataFrame({"time": idx, "nok_per_kwh": np.clip(price, 0.02, None)})


def temperature(start: str = "2026-12-01", hours: int = 24 * 14, seed: int = 2, mean_c: float = -3.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = hourly_index(start, hours)
    diurnal = 2.0 * np.sin(2 * np.pi * (idx.hour.to_numpy() - 9) / 24)
    synoptic = np.cumsum(rng.normal(0, 0.35, hours))
    synoptic -= np.linspace(0, synoptic[-1], hours)  # no drift
    return pd.DataFrame({"time": idx, "air_temperature": mean_c + diurnal + synoptic})


def pv_production(start: str = "2026-06-01", hours: int = 24 * 14, kwp: float = 500.0, lat: float = 59.9, seed: int = 3) -> pd.DataFrame:
    """kWh per hour for a rooftop plant. Clear-sky bell times a cloudiness factor."""
    rng = np.random.default_rng(seed)
    idx = hourly_index(start, hours)
    doy = idx.dayofyear.to_numpy()
    decl = 23.44 * np.sin(np.radians(360 / 365 * (doy - 81)))
    hour_angle = 15 * (idx.hour.to_numpy() + 0.5 - 12.5)
    lat_r, decl_r = np.radians(lat), np.radians(decl)
    sin_el = np.sin(lat_r) * np.sin(decl_r) + np.cos(lat_r) * np.cos(decl_r) * np.cos(np.radians(hour_angle))
    clear = np.clip(sin_el, 0, None) ** 1.2
    cloud = np.repeat(rng.beta(2.5, 1.5, hours // 24 + 1), 24)[:hours]
    kwh = kwp * 0.82 * clear * (0.25 + 0.75 * cloud)
    return pd.DataFrame({"time": idx, "pv_kwh": kwh})


def building_load(start: str = "2026-12-01", hours: int = 24 * 14, base_kw: float = 220.0, seed: int = 4,
                  temp: pd.Series | None = None) -> pd.DataFrame:
    """Commercial building or feeder load: office hours, heating sensitivity, noise."""
    rng = np.random.default_rng(seed)
    idx = hourly_index(start, hours)
    h, dow = idx.hour.to_numpy(), idx.dayofweek.to_numpy()
    occ = np.where((dow < 5) & (h >= 7) & (h <= 17), 1.0, 0.35)
    t = temp.to_numpy() if temp is not None else temperature(start, hours, seed + 10)["air_temperature"].to_numpy()
    heating = np.clip(15 - t, 0, None) * 6.0
    load = base_kw * occ + heating + rng.normal(0, 8, hours)
    return pd.DataFrame({"time": idx, "load_kw": np.clip(load, 5, None), "air_temperature": t})


def road_segments(n: int = 120, seed: int = 5) -> pd.DataFrame:
    """Road stretches shaped like NVDB + accident register fields."""
    rng = np.random.default_rng(seed)
    aadt = rng.lognormal(8.3, 0.8, n).round()                 # annual average daily traffic
    speed = rng.choice([50, 60, 70, 80, 90, 110], n, p=[.15, .15, .2, .3, .15, .05])
    length_km = rng.uniform(0.5, 8.0, n).round(2)
    curvature = rng.gamma(2.0, 0.6, n)                       # proxy: degrees per 100 m
    tunnel = rng.random(n) < 0.08
    winter_ice_days = rng.poisson(35, n)
    rate = 1e-4 * (aadt / 1000) ** 0.8 * (speed / 70) ** 2 * (1 + 0.4 * curvature) * (1 + 0.004 * winter_ice_days)
    exposure_years = 5
    accidents = rng.poisson(rate * length_km * 365 * exposure_years / 10)
    return pd.DataFrame({
        "segment_id": [f"RV{rng.integers(1, 70)}-S{i:03d}" for i in range(n)],
        "aadt": aadt, "speed_limit": speed, "length_km": length_km, "curvature": curvature.round(2),
        "tunnel": tunnel, "ice_days": winter_ice_days, "accidents_5y": accidents,
        "measure_cost_mnok": rng.uniform(0.5, 12.0, n).round(2),
    })


def traffic_volumes(n: int = 120, seed: int = 5) -> pd.DataFrame:
    """Traffic volume objects shaped like NVDB 540 (ÅDT total per road stretch)."""
    seg = road_segments(n=n, seed=seed)
    nums = pd.to_numeric(seg["segment_id"].str.extract(r"RV(\d+)-")[0], errors="coerce").fillna(0).astype(int)
    length_m = (seg["length_km"] * 1000).round(1)
    return pd.DataFrame({
        "id": [f"SYN540-{i:03d}" for i in range(n)],
        "År, gjelder for": 2025,
        "ÅDT, total": seg["aadt"].astype(int),
        "ÅDT, andel lange kjøretøy": 10,
        "Vegkategori": "F",
        "Vegnummer": nums.to_numpy(),
        "Strekning": 1,
        "Delstrekning": 1,
        "Fra meter": 0.0,
        "Til meter": length_m.to_numpy(),
        "Lengde": length_m.to_numpy(),
        "Kortform": [f"FV{num} S1D1 m0-{int(round(lm))}" for num, lm in zip(nums, length_m)],
    })


def machine_sensors(hours: int = 24 * 30, n_assets: int = 6, seed: int = 6,
                    start: str = "2026-11-01") -> pd.DataFrame:
    """Vibration, temperature, current for rotating equipment; two assets degrade."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=hours, freq="h", tz="UTC").tz_convert("Europe/Oslo")
    rows = []
    for a in range(n_assets):
        drift = np.zeros(hours)
        if a in (1, 4):
            start = int(hours * rng.uniform(0.55, 0.75))
            drift[start:] = np.linspace(0, 1, hours - start) ** 2
        vib = 2.0 + 0.2 * rng.standard_normal(hours) + 3.0 * drift
        tmp = 55 + 1.5 * rng.standard_normal(hours) + 12 * drift
        cur = 40 + 1.0 * rng.standard_normal(hours) + 4 * drift
        rows.append(pd.DataFrame({"time": idx, "asset": f"PUMP-{a + 1:02d}", "vibration_mm_s": vib,
                                  "bearing_temp_c": tmp, "current_a": cur, "true_degrading": drift > 0.05}))
    return pd.concat(rows, ignore_index=True)


def voyage_legs(n: int = 8, seed: int = 7) -> pd.DataFrame:
    """Coastal / North Sea legs with distance and time windows (hours)."""
    rng = np.random.default_rng(seed)
    ports = ["Bergen", "Alesund", "Molde", "Kristiansund", "Trondheim", "Bodo", "Tromso", "Hammerfest", "Rotterdam"]
    dist = rng.uniform(60, 420, n).round()
    return pd.DataFrame({
        "leg": [f"{ports[i % len(ports)]}-{ports[(i + 1) % len(ports)]}" for i in range(n)],
        "distance_nm": dist,
        "window_h": (dist / rng.uniform(11.0, 14.0, n)).round(1),
    })


def buildings(n: int = 40, seed: int = 8) -> pd.DataFrame:
    """State building portfolio with energy use and retrofit options."""
    rng = np.random.default_rng(seed)
    area = rng.uniform(1500, 25000, n).round()
    year = rng.integers(1950, 2022, n)
    kwh_m2 = (260 - 1.6 * (year - 1950) + rng.normal(0, 25, n)).clip(70, 320)
    return pd.DataFrame({
        "building_id": [f"SB-{i:03d}" for i in range(n)],
        "area_m2": area, "built": year, "kwh_per_m2": kwh_m2.round(1),
        "retrofit_cost_mnok": (area * rng.uniform(1.2, 3.5, n) / 1000).round(2),
        "retrofit_saving_pct": rng.uniform(0.12, 0.45, n).round(3),
    })


def ssb_population(region: str = "1506", years: int = 5, seed: int = 9) -> pd.DataFrame:
    """Municipal population by year, shaped like SSB table 07459."""
    rng = np.random.default_rng(seed)
    yrs = list(range(2026 - years, 2026))
    persons = (32000 * (1.008 ** np.arange(years)) + rng.normal(0, 60, years)).round()
    return pd.DataFrame({"region": str(region), "year": yrs, "persons": persons})


def place_names(query: str = "Molde", seed: int = 10) -> pd.DataFrame:
    """Place-name hits shaped like Kartverket/Geonorge stedsnavn."""
    return pd.DataFrame([{
        "place_id": "SYN-PLACE-1", "name": query, "object_type": "By",
        "municipality": query, "municipality_number": "1506",
        "county": "Møre og Romsdal", "lat": 62.73752, "lon": 7.15913,
    }])


def addresses(query: str = "Molde", seed: int = 11) -> pd.DataFrame:
    """Address hits shaped like Kartverket/Geonorge adresser."""
    return pd.DataFrame([{
        "address_id": "SYN-ADDR-1", "address_text": f"{query} sentrum 1",
        "postcode": "6413", "post_place": query.upper(),
        "municipality": query.upper(), "municipality_number": "1506",
        "lat": 62.73752, "lon": 7.15913,
    }])


def locationforecast(lat: float = 62.737, lon: float = 7.159, hours: int = 48,
                     seed: int = 12) -> pd.DataFrame:
    """Hourly forecast shaped like MET Norway Locationforecast compact."""
    rng = np.random.default_rng(seed)
    idx = hourly_index("2026-12-16", hours)
    temp = temperature("2026-12-16", hours, seed=seed)["air_temperature"].to_numpy()
    return pd.DataFrame({
        "time": idx, "lat": float(lat), "lon": float(lon),
        "air_temperature": temp,
        "wind_speed": np.clip(rng.normal(6.0, 2.0, hours), 0, None).round(1),
        "precipitation_mm": np.clip(rng.gamma(0.7, 0.4, hours), 0, None).round(1),
        "symbol_code": "cloudy",
    })


def install_sites(n: int = 6, seed: int = 41) -> pd.DataFrame:
    """Synthetic rooftop PV installation portfolio for the FUSen waste workflow."""
    rng = np.random.default_rng(seed)
    roof = rng.choice(["flat_membrane", "tilted_tile", "tilted_metal"], n, p=[0.4, 0.3, 0.3])
    access = rng.choice(["lift", "scaffold", "ladder"], n, p=[0.35, 0.45, 0.20])
    kwp = rng.uniform(70.0, 150.0, n).round(1)
    install_hours = (kwp * rng.uniform(1.0, 1.5, n)).round(1)
    rework_pct = rng.uniform(2.5, 6.5, n).round(2)
    first_time_right = np.clip(100.0 - rework_pct * rng.uniform(1.2, 2.0, n), 85.0, 99.0).round(1)
    return pd.DataFrame({
        "site_id": [f"FUS-S{seed % 100:02d}-{i + 1:02d}" for i in range(n)],
        "roof_type": roof,
        "access": access,
        "crew_id": [f"C{i % 2 + 1}" for i in range(n)],
        "kwp": kwp,
        "panels": np.round(kwp / 0.45).astype(int),
        "install_hours": install_hours,
        "rework_pct": rework_pct,
        "first_time_right_pct": first_time_right,
    })


def install_waste_streams(sites: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Synthetic waste streams per site: kg, NOK, stream and cause."""
    rng = np.random.default_rng(seed)
    streams = (
        ("packaging", "ordering", 1.10, 2.00, 4.0),
        ("rail_offcut", "cutting", 0.45, 0.85, 55.0),
        ("cable_offcut", "cutting", 0.15, 0.28, 120.0),
        ("module_breakage", "handling", 0.20, 0.55, 180.0),
        ("fastener_sealant", "handling", 0.18, 0.36, 25.0),
        ("leftover_stock", "ordering", 0.35, 0.75, 30.0),
    )
    roof_factor = {"flat_membrane": 1.0, "tilted_tile": 1.12, "tilted_metal": 0.94}
    access_factor = {"lift": 0.90, "scaffold": 1.0, "ladder": 1.15}
    rows = []
    for site in sites.itertuples(index=False):
        scale = float(site.kwp) * roof_factor[str(site.roof_type)] * access_factor[str(site.access)]
        for stream, cause, low, high, nok_per_kg in streams:
            kg = scale * rng.uniform(low, high)
            nok = kg * nok_per_kg * rng.uniform(0.9, 1.1)
            rows.append({"site_id": site.site_id, "stream": stream, "cause": cause,
                         "kg": round(float(kg), 3), "nok": round(float(nok), 2)})
    return pd.DataFrame(rows)


def _install_motion_rows(n_cycles: int, seed: int, rater: str) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    codes = ("reach", "grasp", "move", "position", "assemble", "release",
             "inspect", "hold", "search", "wait", "rest")
    weights = np.array([0.14, 0.12, 0.14, 0.10, 0.20, 0.06, 0.08, 0.05, 0.05, 0.04, 0.02])
    duration = {"reach": 1.2, "grasp": 0.9, "move": 2.4, "position": 2.0, "assemble": 4.2,
                "release": 0.7, "inspect": 1.8, "hold": 1.4, "search": 2.8, "wait": 4.5, "rest": 7.0}
    tasks = ("rail_mount", "module_lift", "cable_route", "commissioning")
    rows = []
    for c in range(n_cycles):
        task = tasks[c % len(tasks)]
        n_moves = int(rng.integers(11, 16))
        choices = rng.choice(codes, size=n_moves, p=weights)
        for seq, code in enumerate(choices, start=1):
            code = str(code)
            seconds = duration[code] * float(rng.uniform(0.8, 1.25))
            load = 0.0
            if code in ("move", "position", "assemble") and task == "module_lift":
                load = float(rng.choice([0.0, 12.0, 12.0, 18.0]))
            elif code == "move" and task in ("rail_mount", "cable_route"):
                load = float(rng.uniform(2.0, 8.0))
            posture_p = [0.30, 0.38, 0.27, 0.05] if task == "module_lift" else [0.48, 0.34, 0.15, 0.03]
            posture = int(rng.choice([1, 2, 3, 4], p=posture_p))
            if code == "move":
                travel = float(rng.uniform(0.30, 1.10))
            elif code == "reach":
                travel = float(rng.uniform(0.10, 0.50))
            else:
                travel = 0.0
            sensor = max(0.0, travel * float(rng.normal(1.03, 0.06)))
            rows.append({
                "cycle_id": f"FUS-C{c + 1:02d}", "seq": seq, "site_id": f"S{c % 3 + 1}",
                "crew_id": f"C{c % 2 + 1}", "task": task, "rater": rater, "code": code,
                "duration_s": round(seconds, 2), "load_kg": round(load, 1),
                "posture_score": posture, "hand_travel_m": round(travel, 3),
                "sensor_travel_m": round(sensor, 3),
            })
    return pd.DataFrame(rows)


def install_motion_ratings(n_cycles: int = 24, seed: int = 43) -> pd.DataFrame:
    """Two synthetic raters code the same cycles. Rater B differs on about 6 % of codes."""
    a = _install_motion_rows(n_cycles, seed, "A")
    b = a.copy()
    rng = np.random.default_rng(seed + 17)
    swap = {"reach": "grasp", "grasp": "reach", "move": "position", "position": "move",
            "inspect": "assemble", "search": "inspect"}
    n_diff = max(1, int(round(len(b) * 0.06)))
    indices = rng.choice(len(b), size=min(n_diff, len(b)), replace=False)
    for idx in indices:
        code = str(b.at[idx, "code"])
        if code in swap:
            b.at[idx, "code"] = swap[code]
    b["duration_s"] = (b["duration_s"].to_numpy(float) * rng.normal(1.0, 0.035, len(b))).clip(0.3)
    b["duration_s"] = b["duration_s"].round(2)
    b["rater"] = "B"
    return pd.concat([a, b], ignore_index=True)
