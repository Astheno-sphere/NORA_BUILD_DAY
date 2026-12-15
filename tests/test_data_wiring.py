"""Cached connector inputs flow into workflows and stay labelled per input."""
import json
import os

os.environ["NBD_OFFLINE"] = "1"

import numpy as np
import pandas as pd

from nbd import system
from nbd.connectors import live
from nbd.core.http import _key


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path / "out"))
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setenv("NBD_CACHE_DIR", str(cache))
    return cache


def test_cached_connectors_feed_fusen_and_stay_labelled(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    times = pd.date_range("2023-06-01", periods=24 * 14, freq="h", tz="Europe/Oslo")
    hour = np.arange(len(times))
    pv = pd.DataFrame({"time": times, "pv_kwh": 120.0 * np.clip(np.sin((hour % 24 - 6) / 12 * np.pi), 0, None)})
    prices = pd.DataFrame({"time": times, "nok_per_kwh": 0.7 + 0.4 * np.sin(hour / 8.0) ** 2})
    monkeypatch.setattr(live, "pv_production", lambda *a, **k: (pv, "cache"))
    monkeypatch.setattr(live, "spot_prices", lambda *a, **k: (prices, "cache"))

    run = system.run_workflow("fusen")
    assert run["all_passed"], run["refused"]
    assert run["data_level"] == "mixed"
    levels = {i["key"]: i["level"] for i in run["data_inputs"]}
    assert levels == {"pv": "cache", "prices": "cache", "load": "synthetic"}
    assert run["data_source"] == "pv:cache prices:cache load:synthetic"
    g4 = next(c for c in run["checks"] if c["id"] == "G4_provenance")
    assert g4["passed"] and "2 of 3 inputs live or cached" in g4["detail"]

    run_dir = system.settings().out_dir / "system" / run["run_id"]
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["entries"]["peak_after_kw"]["source"].startswith("pv:cache prices:cache")
    assert report["data_inputs"] == run["data_inputs"]
    brief = (run_dir / "brief.html").read_text(encoding="utf-8")
    assert "Data inputs" in brief and "cache" in brief and "synthetic" in brief
    assert "http" not in brief.replace("http-equiv", "")


def test_ais_cache_feeds_grieg_workflows(tmp_path, monkeypatch):
    cache = _isolate(tmp_path, monkeypatch)
    records = [
        {"mmsi": 257000000 + i, "timestamp": "2026-12-15T08:00:00Z",
         "lon": 5.0 + i * 0.01, "lat": 60.2, "sog": 12.4, "cog": 180.0,
         "ship_type": 70 if i % 2 == 0 else 52}
        for i in range(30)
    ]
    (cache / live.AIS_CACHE).write_text(json.dumps({"records": records}), encoding="utf-8")

    for name in ("grieg", "grieg_offshore"):
        run = system.run_workflow(name)
        assert run["all_passed"], (name, run["refused"])
        levels = {i["key"]: i["level"] for i in run["data_inputs"]}
        assert levels["ais_speed"] == "cache", run["data_source"]
        assert run["data_level"] == "mixed"
        assert run["surface"]["distinct_outcomes"] >= 2


def test_frost_cache_can_replace_synthetic_temperature(tmp_path, monkeypatch):
    cache = _isolate(tmp_path, monkeypatch)
    params = {
        "sources": live.STATIONS["drammen"], "elements": "air_temperature",
        "referencetime": "2026-10-20/2026-12-01", "timeresolutions": "PT1H",
    }
    stamps = pd.date_range("2026-10-20", periods=24 * 42, freq="h", tz="UTC")
    values = (list(range(-5, 3)) * 200)[:len(stamps)]
    rows = [{"referenceTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "observations": [{"value": float(v)}]} for t, v in zip(stamps, values)]
    (cache / f"{_key(live.FROST_URL, params, None)}.json").write_text(
        json.dumps({"data": rows}), encoding="utf-8")

    run = system.run_workflow("glitre")
    assert run["all_passed"], run["refused"]
    levels = {i["key"]: i["level"] for i in run["data_inputs"]}
    assert levels["temperature"] == "cache"
    assert run["data_source"].startswith("temperature:cache")
    assert run["data_level"] == "mixed"
    assert run["surface"]["distinct_outcomes"] >= 2


def test_frost_cache_feeds_glitre_choices_weather(tmp_path, monkeypatch):
    cache = _isolate(tmp_path, monkeypatch)
    params = {
        "sources": live.STATIONS["drammen"], "elements": "air_temperature",
        "referencetime": "2026-01-12/2026-01-19", "timeresolutions": "PT1H",
    }
    stamps = pd.date_range("2026-01-12", periods=24 * 7, freq="h", tz="UTC")
    rows = [{"referenceTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "observations": [{"value": float(-6 + 3 * np.sin(i / 12 * np.pi))}]}
            for i, t in enumerate(stamps)]
    (cache / f"{_key(live.FROST_URL, params, None)}.json").write_text(
        json.dumps({"data": rows}), encoding="utf-8")

    run = system.run_workflow("glitre_choices")
    assert run["all_passed"], run["refused"]
    weather = next(i for i in run["data_inputs"] if i["key"] == "weather")
    assert weather["level"] == "cache"
    assert "Frost" in weather["source"]
    assert weather["rows"] == 24 * 7
    assert run["data_level"] == "mixed"
    assert "weather:cache" in run["data_source"]


def _seed_nvdb(cache, type_id: int, objects: list[dict]) -> None:
    params = {"kommune": 1506, "inkluder": "egenskaper,lokasjon", "antall": 500}
    path = cache / f"{_key(live.NVDB_URL.format(type_id=type_id), params, None)}.json"
    path.write_text(json.dumps({"objekter": objects, "metadata": {"returnert": len(objects)}}), encoding="utf-8")


def _nvdb_fixtures() -> tuple[list[dict], list[dict]]:
    roads = [62] * 10 + [64] * 8 + [39] * 7
    accidents = []
    for i, road in enumerate(roads):
        for j in range(2):
            accidents.append({
                "id": 900000 + i * 10 + j,
                "egenskaper": [
                    {"navn": "Ulykkesdato", "verdi": f"2005-{1 + (i % 12):02d}-{1 + j:02d}"},
                    {"navn": "Historisk vegkategori", "verdi": "Riksveg"},
                    {"navn": "Historisk vegnummer", "verdi": road},
                    {"navn": "Historisk hp", "verdi": 1},
                    {"navn": "Historisk kilometerverdi", "verdi": 100 + i * 150},
                    {"navn": "Fartsgrense", "verdi": 60},
                    {"navn": "ÅDT (Ny)", "verdi": 9999},
                ],
                "lokasjon": {"vegsystemreferanser": []},
            })
    traffic = []
    for road, aadt in ((62, 1200), (64, 2400), (39, 3600)):
        traffic.append({
            "id": 800000 + road,
            "egenskaper": [
                {"navn": "År, gjelder for", "verdi": 2025},
                {"navn": "ÅDT, total", "verdi": aadt},
                {"navn": "ÅDT, andel lange kjøretøy", "verdi": 10},
            ],
            "lokasjon": {
                "vegsystemreferanser": [{
                    "vegsystem": {"vegkategori": "F" if road != 39 else "E", "nummer": road},
                    "strekning": {"strekning": 1, "delstrekning": 1, "fra_meter": 0.0, "til_meter": 5000.0},
                    "kortform": f"FV{road} S1D1 m0-5000",
                }],
                "lengde": 5000.0,
            },
        })
    return accidents, traffic


def test_nvdb_traffic_volumes_join_vegvesen_workflow(tmp_path, monkeypatch):
    cache = _isolate(tmp_path, monkeypatch)
    accidents, traffic = _nvdb_fixtures()
    _seed_nvdb(cache, 570, accidents)
    _seed_nvdb(cache, 540, traffic)

    vol, src = live.nvdb_objects("trafikkmengde", 1506, 500)
    assert src == "cache"
    assert {"Vegnummer", "Strekning", "Fra meter", "Til meter", "ÅDT, total"}.issubset(vol.columns)

    run = system.run_workflow("vegvesen")
    assert run["all_passed"], run["refused"]
    levels = {i["key"]: i["level"] for i in run["data_inputs"]}
    assert levels == {"accidents": "cache", "traffic_volume": "cache", "speed_limit": "cache",
                      "length_km": "synthetic", "costs": "synthetic", "covariates": "synthetic"}
    assert run["data_level"] == "mixed"
    assert run["data_source"] == ("accidents:cache traffic_volume:cache speed_limit:cache "
                                   "length_km:synthetic costs:synthetic covariates:synthetic")
    traffic_input = next(i for i in run["data_inputs"] if i["key"] == "traffic_volume")
    assert "540" in traffic_input["source"]
    assert "matched 25 of 25" in traffic_input["note"]
    g4 = next(c for c in run["checks"] if c["id"] == "G4_provenance")
    assert g4["passed"] and "3 of 6 inputs live or cached" in g4["detail"]

    result = pd.read_csv(tmp_path / "out" / "system" / run["run_id"] / "result.csv")
    assert set(result["aadt"].unique()) == {1200.0, 2400.0, 3600.0}


def test_vegvesen_traffic_falls_back_to_synthetic_when_540_is_missing(tmp_path, monkeypatch):
    cache = _isolate(tmp_path, monkeypatch)
    accidents, _ = _nvdb_fixtures()
    _seed_nvdb(cache, 570, accidents)

    run = system.run_workflow("vegvesen")
    assert run["all_passed"], run["refused"]
    levels = {i["key"]: i["level"] for i in run["data_inputs"]}
    assert levels["accidents"] == "cache"
    assert levels["traffic_volume"] == "synthetic"
    assert levels["speed_limit"] == "cache"
    assert run["data_level"] == "mixed"
    assert "traffic_volume:synthetic" in run["data_source"]
    traffic_input = next(i for i in run["data_inputs"] if i["key"] == "traffic_volume")
    assert "synthetic" in traffic_input["source"].lower()
    result = pd.read_csv(tmp_path / "out" / "system" / run["run_id"] / "result.csv")
    assert np.isfinite(result["aadt"]).all() and (result["aadt"] > 0).all()


def test_pv_production_handles_autumn_dst_fold(monkeypatch):
    stamps = pd.date_range("2023-10-28", periods=24 * 4, freq="h", tz="UTC")
    payload = {"outputs": {"hourly": [
        {"time": t.strftime("%Y%m%d:%H%M"), "P": 1000.0} for t in stamps
    ]}}
    monkeypatch.setattr(live, "get_json", lambda *a, **k: (payload, "cache"))
    df, src = live.pv_production(start="2023-10-28", days=4, year=2023)
    assert src == "cache"
    assert len(df) > 90
    assert str(df["time"].dt.tz) == "Europe/Oslo"
    assert df["pv_kwh"].notna().all()
