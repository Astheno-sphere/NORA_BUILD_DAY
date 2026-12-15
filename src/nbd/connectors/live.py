"""Connectors to public Norwegian / EU data sources.

Every function returns (DataFrame, source) with source in {"live", "cache", "synthetic"}.
If the API is unreachable or the key is missing, it falls back to cache, then to the
matching generator in synthetic.py. So a demo never dies on bad Wi-Fi.

Endpoints written from public docs; run `nbd prefetch` on your laptop once to verify
each one and to fill the cache before 16 Dec.
"""

from __future__ import annotations

import json
import time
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
    s = settings()
    cid = s.frost_client_id
    end = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    # Offline (or with a cache and no key) still reads a previously cached Frost response.
    if cid or s.offline:
        data, src = get_json(FROST_URL, params={
            "sources": STATIONS.get(station, station), "elements": "air_temperature",
            "referencetime": f"{start}/{end}", "timeresolutions": "PT1H",
        }, auth=(cid, s.frost_client_secret or "") if cid else None)
        if data and data.get("data"):
            rows = [(r["referenceTime"], r["observations"][0]["value"]) for r in data["data"] if r.get("observations")]
            df = pd.DataFrame(rows, columns=["time", "air_temperature"])
            df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_convert("Europe/Oslo")
            return df.drop_duplicates("time"), src
        if not (data and data.get("data")):
            print(f"temperature: Frost no usable data (src={src}, keys={list(data)[:5] if isinstance(data, dict) else type(data).__name__})")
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
        # Floor in UTC before converting to local time: flooring a local tz-aware
        # series fails at the autumn DST fold (e.g. 2023-10-29 02:00 in Oslo).
        stamps = pd.to_datetime(df["time"], format="%Y%m%d:%H%M", utc=True)
        df["time"] = stamps.dt.floor("h").dt.tz_convert("Europe/Oslo")
        df["pv_kwh"] = df["P"] / 1000.0
        s = pd.Timestamp(start).tz_localize("Europe/Oslo", ambiguous="NaT", nonexistent="shift_forward")
        df = df[(df["time"] >= s) & (df["time"] < s + pd.Timedelta(days=days))]
        return df[["time", "pv_kwh"]].reset_index(drop=True), src
    return syn.pv_production(start, 24 * days, kwp, lat), "synthetic"


# ---------------------------------------------------------------- Statens vegvesen NVDB
NVDB_URL = "https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{type_id}"
NVDB_TYPES = {"trafikkulykke": 570, "bru": 60, "fartsgrense": 105, "trafikkmengde": 540, "tunnel": 581}


def nvdb_objects(type_name: str = "trafikkulykke", kommune: int = 1506, limit: int = 500) -> tuple[pd.DataFrame, str]:
    """Road objects with properties and road location flattened to columns.

    One row per vegsystemreference: an object that spans several stretches gives one
    row per stretch, so traffic volumes (type 540) can be joined per road and stretch.
    kommune 1506 = Molde, 301 = Oslo.
    """
    type_id = NVDB_TYPES.get(type_name, type_name)
    data, src = get_json(NVDB_URL.format(type_id=type_id),
                         params={"kommune": kommune, "inkluder": "egenskaper,lokasjon", "antall": limit},
                         headers={"X-Client": "nbd-nora-build-day"})
    if data and data.get("objekter"):
        rows = []
        for o in data["objekter"]:
            base = {"id": o.get("id")}
            for e in o.get("egenskaper", []):
                base[e.get("navn")] = e.get("verdi")
            loc = o.get("lokasjon") or {}
            refs = loc.get("vegsystemreferanser") or [None]
            for ref in refs:
                ref = ref or {}
                vs = ref.get("vegsystem") or {}
                st = ref.get("strekning") or {}
                row = dict(base)
                row.update({
                    "Vegkategori": vs.get("vegkategori"),
                    "Vegnummer": vs.get("nummer"),
                    "Strekning": st.get("strekning"),
                    "Delstrekning": st.get("delstrekning"),
                    "Fra meter": st.get("fra_meter"),
                    "Til meter": st.get("til_meter"),
                    "Lengde": loc.get("lengde"),
                    "Kortform": ref.get("kortform"),
                })
                rows.append(row)
        return pd.DataFrame(rows), src
    if str(type_id) == str(NVDB_TYPES["trafikkmengde"]):
        return syn.traffic_volumes(), "synthetic"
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


# ---------------------------------------------------------------- Brønnøysund Enhetsregisteret
BRREG_URL = "https://data.brreg.no/enhetsregisteret/api/enheter"


def _brreg_record(e: dict) -> dict:
    addr = e.get("forretningsadresse") or {}
    return {
        "orgnr": e.get("organisasjonsnummer"), "name": e.get("navn"),
        "form": (e.get("organisasjonsform") or {}).get("kode"), "employees": e.get("antallAnsatte"),
        "industry": (e.get("naeringskode1") or {}).get("beskrivelse"),
        "nace": (e.get("naeringskode1") or {}).get("kode"),
        "address": ", ".join(addr.get("adresse") or []), "postcode": addr.get("postnummer"),
        "city": addr.get("poststed"), "municipality": addr.get("kommune"), "website": e.get("hjemmeside"),
        "founded": e.get("stiftelsesdato"),
    }


def brreg_lookup(orgnr: str | None = None, name: str | None = None) -> tuple[dict | None, str]:
    """One company from the register: by orgnr if given, else the largest match on name."""
    if orgnr:
        data, src = get_json(f"{BRREG_URL}/{orgnr}")
        if data and data.get("organisasjonsnummer"):
            return _brreg_record(data), src
    if name:
        data, src = get_json(BRREG_URL, params={"navn": name, "size": 20})
        hits = ((data or {}).get("_embedded") or {}).get("enheter") or []
        if hits:
            best = max(hits, key=lambda e: e.get("antallAnsatte") or 0)
            return _brreg_record(best), src
    return None, "none"


# ---------------------------------------------------------------- BarentsWatch AIS (vendored offsim client)
AIS_CACHE = "barentswatch_ais_latest.json"
AIS_COLUMNS = ["mmsi", "timestamp", "lon", "lat", "sog", "cog", "ship_type"]


def _ais_cache_read(bbox: tuple[float, float, float, float] | None = None) -> pd.DataFrame | None:
    from ..vendor.offsim import ais
    path = settings().cache_dir / AIS_CACHE
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("records", payload) if isinstance(payload, dict) else payload
        if not records:
            return None
        df = ais.load_ais(pd.DataFrame(records))
        if bbox:
            df = ais.filter_ais(df, bbox=bbox)
        return df
    except Exception:
        return None


def barentswatch_ais(bbox: tuple[float, float, float, float] | None = None) -> tuple[pd.DataFrame, str]:
    """Latest AIS positions (needs BW_CLIENT_ID / BW_CLIENT_SECRET). bbox = (west, south, east, north).

    Live fetch writes a small normalized cache (AIS_CACHE) so offline workflows can reuse it.
    """
    from ..vendor.offsim import barentswatch as bw
    from ..vendor.offsim import ais
    s = settings()
    empty = pd.DataFrame(columns=AIS_COLUMNS)
    if not s.offline and bw.credentials_available():
        try:
            recs = bw.BarentsWatch().latest()  # already normalised by the client
            df_all = ais.load_ais(pd.DataFrame(recs))
            if len(df_all):
                path = s.cache_dir / AIS_CACHE
                path.parent.mkdir(parents=True, exist_ok=True)
                payload = {"fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "source": "BarentsWatch AIS latest", "records": df_all.to_dict(orient="records")}
                path.write_text(json.dumps(payload, default=str), encoding="utf-8")
            df = ais.filter_ais(df_all, bbox=bbox) if bbox else df_all
            return df, "live"
        except Exception as e:
            print(f"barentswatch_ais: live fetch failed ({type(e).__name__}: {e}); falling back")
            cached = _ais_cache_read(bbox)
            if cached is not None:
                return cached, "cache"
            return empty, "synthetic"
    cached = _ais_cache_read(bbox)
    if cached is not None:
        return cached, "cache"
    return empty, "synthetic"


# ---------------------------------------------------------------- Entur departures (vendored offsim client)
def entur_departures(stop_place_id: str = "NSR:StopPlace:58366", n: int = 10) -> tuple[pd.DataFrame, str]:
    """Next departures from a stop place (default: Oslo S). Needs ENTUR_CLIENT_NAME (any 'company-app' string)."""
    from ..vendor.offsim import entur
    if settings().offline:
        return pd.DataFrame(), "synthetic"
    try:
        return entur.departures(stop_place_id, n), "live"
    except Exception:
        return pd.DataFrame(), "synthetic"


# ---------------------------------------------------------------- SSB PxWeb (keyless)
SSB_POPULATION_URL = "https://data.ssb.no/api/v0/en/table/07459"


def ssb_population(region: str = "1506", years: int = 5) -> tuple[pd.DataFrame, str]:
    """Municipal population by year from SSB table 07459 (1506 = Molde). Keyless."""
    query = {"query": [
        {"code": "Region", "selection": {"filter": "item", "values": [str(region)]}},
        {"code": "ContentsCode", "selection": {"filter": "item", "values": ["Personer1"]}},
        {"code": "Tid", "selection": {"filter": "top", "values": [str(years)]}},
    ], "response": {"format": "json-stat2"}}
    data, src = get_json(SSB_POPULATION_URL, post_json=query)
    try:
        tid = data["dimension"]["Tid"]["category"]["index"]
        yrs = sorted(tid, key=tid.get)
        values = data["value"]
        if len(values) == len(yrs) and yrs:
            return pd.DataFrame({"region": str(region),
                                 "year": [int(y) for y in yrs],
                                 "persons": [float(v) for v in values]}), src
    except (TypeError, KeyError, ValueError):
        pass
    return syn.ssb_population(str(region), years), "synthetic"


# ---------------------------------------------------------------- Kartverket / Geonorge (keyless)
KARTVERKET_STEDSNAVN_URL = "https://ws.geonorge.no/stedsnavn/v1/navn"
KARTVERKET_ADRESSER_URL = "https://ws.geonorge.no/adresser/v1/sok"


def kartverket_place_names(query: str = "Molde", limit: int = 10) -> tuple[pd.DataFrame, str]:
    """Place-name search from Kartverket/Geonorge. Keyless."""
    data, src = get_json(KARTVERKET_STEDSNAVN_URL,
                         params={"sok": query, "treffPerSide": limit})
    hits = (data or {}).get("navn") or []
    if hits:
        rows = []
        for h in hits:
            kommune = (h.get("kommuner") or [{}])[0]
            fylke = (h.get("fylker") or [{}])[0]
            punkt = h.get("representasjonspunkt") or {}
            rows.append({
                "place_id": str(h.get("stedsnummer")), "name": h.get("skrivemåte"),
                "object_type": h.get("navneobjekttype"),
                "municipality": kommune.get("kommunenavn"),
                "municipality_number": kommune.get("kommunenummer"),
                "county": fylke.get("fylkesnavn"),
                "lat": punkt.get("nord"), "lon": punkt.get("øst"),
            })
        return pd.DataFrame(rows), src
    return syn.place_names(query), "synthetic"


def kartverket_addresses(query: str = "Molde", limit: int = 10) -> tuple[pd.DataFrame, str]:
    """Address search from Kartverket/Geonorge. Keyless."""
    data, src = get_json(KARTVERKET_ADRESSER_URL,
                         params={"sok": query, "treffPerSide": limit})
    hits = (data or {}).get("adresser") or []
    if hits:
        rows = []
        for h in hits:
            punkt = h.get("representasjonspunkt") or {}
            rows.append({
                "address_id": str(h.get("adresseid")), "address_text": h.get("adressetekst"),
                "postcode": h.get("postnummer"), "post_place": h.get("poststed"),
                "municipality": h.get("kommunenavn"),
                "municipality_number": h.get("kommunenummer"),
                "lat": punkt.get("lat"), "lon": punkt.get("lon"),
            })
        return pd.DataFrame(rows), src
    return syn.addresses(query), "synthetic"


# ---------------------------------------------------------------- MET Norway Locationforecast (keyless)
MET_LOCATIONFORECAST_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"


def met_locationforecast(lat: float = 62.737, lon: float = 7.159,
                         hours: int = 48) -> tuple[pd.DataFrame, str]:
    """Hourly forecast from MET Norway. Keyless; get_json sends the identifying
    User-Agent (app + repo) that api.met.no requires."""
    data, src = get_json(MET_LOCATIONFORECAST_URL, params={"lat": lat, "lon": lon})
    series = ((data or {}).get("properties") or {}).get("timeseries") or []
    if series:
        rows = []
        for entry in series[:hours]:
            details = ((entry.get("data") or {}).get("instant") or {}).get("details") or {}
            next_1h = (entry.get("data") or {}).get("next_1_hours") or {}
            rows.append({
                "time": entry.get("time"), "lat": float(lat), "lon": float(lon),
                "air_temperature": details.get("air_temperature"),
                "wind_speed": details.get("wind_speed"),
                "precipitation_mm": (next_1h.get("details") or {}).get("precipitation_amount"),
                "symbol_code": (next_1h.get("summary") or {}).get("symbol_code"),
            })
        df = pd.DataFrame(rows)
        df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_convert("Europe/Oslo")
        return df, src
    return syn.locationforecast(lat, lon, hours), "synthetic"


# ---------------------------------------------------------- data contract wiring
# Every public connector is wrapped so its frame passes a Pandera contract and
# lands in a timestamped Parquet snapshot with a drift check. Tests may monkeypatch
# these names directly; a patched function bypasses the wrapper as intended.
from ..contracts import contracted as _contracted  # noqa: E402


def _nvdb_contract(args: tuple, kwargs: dict, source: str) -> str:
    type_name = kwargs.get("type_name", args[0] if args else "trafikkulykke")
    type_id = NVDB_TYPES.get(type_name, type_name)
    if str(type_id) == str(NVDB_TYPES["trafikkmengde"]):
        return "nvdb_traffic_volumes"
    if source == "synthetic":
        return "road_segments"
    if str(type_id) == str(NVDB_TYPES["trafikkulykke"]):
        return "nvdb_accidents"
    return "nvdb_objects"


for _fn_name, _contract_name in (
    ("spot_prices", "spot_prices"),
    ("temperature", "temperature"),
    ("pv_production", "pv_production"),
    ("nvdb_objects", "nvdb_objects"),
    ("traffic_points", "traffic_points"),
    ("traffic_hourly", "traffic_hourly"),
    ("brreg_lookup", "brreg_lookup"),
    ("barentswatch_ais", "barentswatch_ais"),
    ("entur_departures", "entur_departures"),
    ("ssb_population", "ssb_population"),
    ("kartverket_place_names", "kartverket_place_names"),
    ("kartverket_addresses", "kartverket_addresses"),
    ("met_locationforecast", "met_locationforecast"),
):
    globals()[_fn_name] = _contracted(
        _contract_name, _nvdb_contract if _fn_name == "nvdb_objects" else None
    )(globals()[_fn_name])
