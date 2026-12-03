"""Connectors to public Norwegian / EU data sources.

Every function returns (DataFrame, source) with source in {"live", "cache", "synthetic"}.
If the API is unreachable or the key is missing, it falls back to cache, then to the
matching generator in synthetic.py. So a demo never dies on bad Wi-Fi.

Endpoints written from public docs; run `nbd prefetch` on your laptop once to verify
each one and to fill the cache before 16 Dec.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from ..config import settings
from ..core.http import get_json
from . import synthetic as syn

# ---------------------------------------------------------------- electricity prices
PRICES_URL = "https://www.hvakosterstrommen.no/api/v1/prices/{y}/{m:02d}-{d:02d}_{area}.json"


def spot_prices(start: str = "2026-12-01", days: int = 7, area: str | None = None) -> tuple[pd.DataFrame, str]:
    """Day-ahead prices in NOK/kWh, hourly mean (API may serve 15-min slots)."""
    area = area or settings().price_area
    d0 = date.fromisoformat(start)
    frames, sources = [], set()
    for i in range(days):
        d = d0 + timedelta(days=i)
        data, src = get_json(PRICES_URL.format(y=d.year, m=d.month, d=d.day, area=area))
        if data is None:
            break
        sources.add(src)
        df = pd.DataFrame(data)
        df["time"] = pd.to_datetime(df["time_start"], utc=True).dt.tz_convert("Europe/Oslo")
        frames.append(df[["time", "NOK_per_kWh"]].rename(columns={"NOK_per_kWh": "nok_per_kwh"}))
    if len(frames) == days:
        out = pd.concat(frames).set_index("time").resample("h").mean().reset_index()
        return out, "cache" if "cache" in sources else "live"
    return syn.spot_prices(start, 24 * days), "synthetic"


# ---------------------------------------------------------------- met.no Frost
FROST_URL = "https://frost.met.no/observations/v0.jsonld"
STATIONS = {"oslo_blindern": "SN18700", "molde": "SN62480", "bergen_florida": "SN50540", "drammen": "SN26990"}


def temperature(station: str = "oslo_blindern", start: str = "2026-11-01", days: int = 14) -> tuple[pd.DataFrame, str]:
    cid = settings().frost_client_id
    end = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    if cid:
        data, src = get_json(FROST_URL, params={
            "sources": STATIONS.get(station, station), "elements": "air_temperature",
            "referencetime": f"{start}/{end}", "timeresolutions": "PT1H",
        }, auth=(cid, ""))
        if data and data.get("data"):
            rows = [(r["referenceTime"], r["observations"][0]["value"]) for r in data["data"] if r.get("observations")]
            df = pd.DataFrame(rows, columns=["time", "air_temperature"])
            df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_convert("Europe/Oslo")
            return df.drop_duplicates("time"), src
    return syn.temperature(start, 24 * days), "synthetic"


# ---------------------------------------------------------------- PVGIS (EU JRC)
PVGIS_URL = "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc"


def pv_production(lat: float = 59.91, lon: float = 10.75, kwp: float = 500.0, year: int = 2023,
                  start: str = "2023-06-01", days: int = 14) -> tuple[pd.DataFrame, str]:
    """Hourly PV output in kWh for a typical rooftop plant (14 % system loss)."""
    data, src = get_json(PVGIS_URL, params={
        "lat": lat, "lon": lon, "pvcalculation": 1, "peakpower": kwp, "loss": 14,
        "angle": 25, "aspect": 0, "startyear": year, "endyear": year, "outputformat": "json",
    })
    if data and "outputs" in data:
        df = pd.DataFrame(data["outputs"]["hourly"])
        df["time"] = pd.to_datetime(df["time"], format="%Y%m%d:%H%M", utc=True).dt.tz_convert("Europe/Oslo").dt.floor("h")
        df["pv_kwh"] = df["P"] / 1000.0
        s = pd.Timestamp(start, tz="Europe/Oslo")
        df = df[(df["time"] >= s) & (df["time"] < s + pd.Timedelta(days=days))]
        return df[["time", "pv_kwh"]].reset_index(drop=True), src
    return syn.pv_production(start, 24 * days, kwp, lat), "synthetic"


# ---------------------------------------------------------------- Statens vegvesen NVDB
NVDB_URL = "https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{type_id}"
NVDB_TYPES = {"trafikkulykke": 570, "bru": 60, "fartsgrense": 105, "trafikkmengde": 540, "tunnel": 581}


def nvdb_objects(type_name: str = "trafikkulykke", kommune: int = 1506, limit: int = 500) -> tuple[pd.DataFrame, str]:
    """Road objects with their properties flattened to columns. kommune 1506 = Molde, 301 = Oslo."""
    type_id = NVDB_TYPES.get(type_name, type_name)
    data, src = get_json(NVDB_URL.format(type_id=type_id),
                         params={"kommune": kommune, "inkluder": "egenskaper,lokasjon", "antall": limit},
                         headers={"X-Client": "nbd-nora-build-day"})
    if data and data.get("objekter"):
        rows = []
        for o in data["objekter"]:
            row = {"id": o.get("id")}
            for e in o.get("egenskaper", []):
                row[e.get("navn")] = e.get("verdi")
            rows.append(row)
        return pd.DataFrame(rows), src
    return syn.road_segments(), "synthetic"


# ---------------------------------------------------------------- Statens vegvesen Trafikkdata (GraphQL)
TRAFIKK_URL = "https://trafikkdata-api.atlas.vegvesen.no/"


def traffic_points(county: int = 15) -> tuple[pd.DataFrame, str]:
    """Traffic registration points in a county (15 = More og Romsdal, 3 = Oslo)."""
    q = {"query": """{ trafficRegistrationPoints(searchQuery: {countyNumbers: [%d]}) {
        id name location { coordinates { latLon { lat lon } } } } }""" % county}
    data, src = get_json(TRAFIKK_URL, post_json=q)
    pts = (data or {}).get("data", {}).get("trafficRegistrationPoints")
    if pts:
        return pd.DataFrame([{"id": p["id"], "name": p["name"],
                              "lat": p["location"]["coordinates"]["latLon"]["lat"],
                              "lon": p["location"]["coordinates"]["latLon"]["lon"]} for p in pts]), src
    return pd.DataFrame(columns=["id", "name", "lat", "lon"]), "synthetic"


def traffic_hourly(point_id: str, start: str = "2026-11-01T00:00:00+01:00", end: str = "2026-11-08T00:00:00+01:00") -> tuple[pd.DataFrame, str]:
    q = {"query": """{ trafficData(trafficRegistrationPointId: "%s") { volume { byHour(from: "%s", to: "%s") {
        edges { node { from total { volumeNumbers { volume } } } } } } } }""" % (point_id, start, end)}
    data, src = get_json(TRAFIKK_URL, post_json=q)
    try:
        edges = data["data"]["trafficData"]["volume"]["byHour"]["edges"]
        df = pd.DataFrame([{"time": e["node"]["from"],
                            "volume": (e["node"]["total"]["volumeNumbers"] or {}).get("volume")} for e in edges])
        df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_convert("Europe/Oslo")
        return df, src
    except (TypeError, KeyError):
        return pd.DataFrame(columns=["time", "volume"]), "synthetic"
