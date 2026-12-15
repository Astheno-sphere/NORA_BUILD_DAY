"""Live probes: one small request per external source, checking it answers in the shape the code expects.

Same idea as offshore_simulations' offsim.live.probes. Run weekly by the live-check workflow, which
writes docs/LIVE_STATUS.md and opens an issue when a source breaks. Locally: `nbd probe`.
"""

from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Callable

import requests

UA = {"User-Agent": "nbd-nora-build-day/0.1 (github.com/Astheno-sphere/NORA_BUILD_DAY)"}


def _get(url, **kw):
    return requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=15, **kw)


def p_prices():
    d = date.today()
    r = _get(f"https://www.hvakosterstrommen.no/api/v1/prices/{d.year}/{d.month:02d}-{d.day:02d}_NO1.json")
    js = r.json()
    assert isinstance(js, list) and "NOK_per_kWh" in js[0], "missing NOK_per_kWh"
    return f"{len(js)} slots"


def p_pvgis():
    r = _get("https://re.jrc.ec.europa.eu/api/v5_3/PVcalc", params={"lat": 59.9, "lon": 10.75, "peakpower": 1, "loss": 14, "outputformat": "json"})
    js = r.json()
    assert "outputs" in js, "missing outputs"
    return f"E_y={js['outputs']['totals']['fixed']['E_y']}"


def p_frost():
    cid = os.getenv("FROST_CLIENT_ID")
    if not cid:
        return "skipped (no FROST_CLIENT_ID)"
    d = date.today() - timedelta(days=2)
    r = requests.get("https://frost.met.no/observations/v0.jsonld",
                     auth=(cid.strip(), (os.getenv("FROST_CLIENT_SECRET") or "").strip()), timeout=15,
                     params={"sources": "SN18700", "elements": "air_temperature", "referencetime": f"{d}/{d + timedelta(days=1)}"})
    assert r.status_code == 200 and r.json().get("data"), f"HTTP {r.status_code}"
    return f"{len(r.json()['data'])} obs"


def p_nvdb():
    counts = []
    for type_id in (570, 540):
        r = _get(f"https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{type_id}",
                 params={"kommune": 1506, "antall": 5, "inkluder": "egenskaper"}, headers={"X-Client": "nbd-nora-build-day"})
        js = r.json()
        assert "objekter" in js, f"HTTP {r.status_code}, keys {list(js)[:5]}"
        counts.append(len(js["objekter"]))
    return f"{counts[0]} accidents, {counts[1]} traffic volumes"


def p_trafikkdata():
    r = requests.post("https://trafikkdata-api.atlas.vegvesen.no/", headers=UA, timeout=15,
                      json={"query": "{ trafficRegistrationPoints(searchQuery: {countyNumbers: [15]}) { id } }"})
    pts = r.json()["data"]["trafficRegistrationPoints"]
    return f"{len(pts)} points"


def p_brreg():
    js = _get("https://data.brreg.no/enhetsregisteret/api/enheter", params={"navn": "STATSBYGG", "size": 1}).json()
    assert js["_embedded"]["enheter"][0]["organisasjonsnummer"], "no orgnr"
    return js["_embedded"]["enheter"][0]["navn"]


def p_entur():
    name = os.getenv("ENTUR_CLIENT_NAME")
    if not name:
        return "skipped (no ENTUR_CLIENT_NAME)"
    r = requests.post("https://api.entur.io/journey-planner/v3/graphql", timeout=15,
                      headers={**UA, "ET-Client-Name": name},
                      json={"query": '{ stopPlace(id: "NSR:StopPlace:58366") { name } }'})
    return r.json()["data"]["stopPlace"]["name"]


def p_barentswatch():
    cid, secret = os.getenv("BW_CLIENT_ID"), os.getenv("BW_CLIENT_SECRET")
    if not (cid and secret):
        return "skipped (no BW_CLIENT_ID)"
    r = requests.post("https://id.barentswatch.no/connect/token", headers=UA, timeout=15,
                      data={"grant_type": "client_credentials", "client_id": cid.strip(),
                            "client_secret": secret.strip(), "scope": "ais"})
    assert r.status_code == 200 and r.json().get("access_token"), \
        f"HTTP {r.status_code}: {r.text[:160]}"
    return "token ok"


def p_ssb():
    q = {"query": [
        {"code": "Region", "selection": {"filter": "item", "values": ["1506"]}},
        {"code": "ContentsCode", "selection": {"filter": "item", "values": ["Personer1"]}},
        {"code": "Tid", "selection": {"filter": "top", "values": ["1"]}},
    ], "response": {"format": "json-stat2"}}
    r = requests.post("https://data.ssb.no/api/v0/en/table/07459", headers=UA, timeout=15, json=q)
    js = r.json()
    assert js.get("value"), f"HTTP {r.status_code}, no value"
    return f"Molde population {int(js['value'][0])}"


def p_kartverket():
    places = _get("https://ws.geonorge.no/stedsnavn/v1/navn",
                  params={"sok": "Molde", "treffPerSide": 1}).json()
    assert places.get("navn"), "no place-name hits"
    addrs = _get("https://ws.geonorge.no/adresser/v1/sok",
                 params={"sok": "Molde", "treffPerSide": 1}).json()
    assert addrs.get("adresser"), "no address hits"
    return f"{places['navn'][0]['skrivemåte']}, {addrs['adresser'][0]['adressetekst']}"


def p_met_locationforecast():
    r = _get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
             params={"lat": 62.737, "lon": 7.159})
    series = r.json()["properties"]["timeseries"]
    assert series, "empty timeseries"
    temp = series[0]["data"]["instant"]["details"]["air_temperature"]
    return f"{len(series)} steps, Molde {temp} C"


PROBES: dict[str, Callable[[], str]] = {
    "prices": p_prices, "pvgis": p_pvgis, "frost": p_frost, "nvdb": p_nvdb, "trafikkdata": p_trafikkdata,
    "brreg": p_brreg, "entur": p_entur, "barentswatch": p_barentswatch,
    "ssb": p_ssb, "kartverket": p_kartverket, "met_locationforecast": p_met_locationforecast,
}


def run_all(only: list[str] | None = None) -> list[dict]:
    out = []
    for name, fn in PROBES.items():
        if only and name not in only:
            continue
        t0 = time.time()
        try:
            msg = fn()
            status = "skipped" if msg.startswith("skipped") else "ok"
        except Exception as e:
            msg, status = f"{type(e).__name__}: {e}"[:200], "fail"
        out.append({"probe": name, "status": status, "detail": msg, "ms": int((time.time() - t0) * 1000)})
    return out


def markdown(results: list[dict]) -> str:
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# Live status\n\nGenerated {when} by the live-check workflow.\n", "| Probe | Status | Detail | ms |", "|---|---|---|---|"]
    lines += [f"| {r['probe']} | {r['status']} | {r['detail']} | {r['ms']} |" for r in results]
    return "\n".join(lines) + "\n"
