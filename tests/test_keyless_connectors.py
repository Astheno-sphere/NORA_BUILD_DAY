"""Keyless connectors: SSB PxWeb, Kartverket/Geonorge, MET Locationforecast.

No test touches the network: live payloads are monkeypatched, fallback is
forced by returning (None, "none") from get_json.
"""
import os

os.environ["NBD_OFFLINE"] = "1"

import pytest

from nbd import contracts
from nbd.connectors import live, probes, synthetic as syn


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path))
    return tmp_path


def test_probe_registration():
    for name in ("ssb", "kartverket", "met_locationforecast"):
        assert name in probes.PROBES
        assert callable(probes.PROBES[name])


def test_contract_shapes_accept_synthetic_frames(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    for name, frame in (
        ("ssb_population", syn.ssb_population()),
        ("kartverket_place_names", syn.place_names()),
        ("kartverket_addresses", syn.addresses()),
        ("met_locationforecast", syn.locationforecast()),
    ):
        clean = contracts.validate_and_store(name, frame, "synthetic", "test")
        assert len(clean) == len(frame)
        meta = contracts.status()["contracts"][name]
        assert meta["last_source"] == "synthetic"
        assert meta["latest_snapshot"].endswith(".parquet")


def test_contract_violation_fails_loudly(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    bad = syn.ssb_population()
    bad.loc[0, "persons"] = -5
    with pytest.raises(contracts.ContractError):
        contracts.validate_frame("ssb_population", bad)


def test_offline_fallback_is_labelled_synthetic(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setattr(live, "get_json", lambda *a, **k: (None, "none"))
    for fn, contract in (
        (live.ssb_population, "ssb_population"),
        (live.kartverket_place_names, "kartverket_place_names"),
        (live.kartverket_addresses, "kartverket_addresses"),
        (live.met_locationforecast, "met_locationforecast"),
    ):
        df, src = fn()
        assert src == "synthetic", fn.__name__
        assert len(df) > 0
        assert contracts.status()["contracts"][contract]["last_source"] == "synthetic"


def test_cached_payloads_parse_and_keep_cache_label(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    payloads = {
        live.SSB_POPULATION_URL: {
            "dimension": {"Tid": {"category": {"index": {"2024": 0, "2025": 1}}}},
            "value": [32000, 32300],
        },
        live.KARTVERKET_STEDSNAVN_URL: {"navn": [{
            "stedsnummer": 375055, "skrivemåte": "Molde", "navneobjekttype": "By",
            "kommuner": [{"kommunenavn": "Molde", "kommunenummer": "1506"}],
            "fylker": [{"fylkesnavn": "Møre og Romsdal"}],
            "representasjonspunkt": {"nord": 62.73752, "øst": 7.15913},
        }]},
        live.KARTVERKET_ADRESSER_URL: {"adresser": [{
            "adresseid": 123, "adressetekst": "Storgata 1", "postnummer": "6413",
            "poststed": "MOLDE", "kommunenavn": "MOLDE", "kommunenummer": "1506",
            "representasjonspunkt": {"lat": 62.737, "lon": 7.159},
        }]},
        live.MET_LOCATIONFORECAST_URL: {"properties": {"timeseries": [{
            "time": "2026-12-16T09:00:00Z",
            "data": {"instant": {"details": {"air_temperature": 2.5, "wind_speed": 5.0}},
                     "next_1_hours": {"summary": {"symbol_code": "cloudy"},
                                      "details": {"precipitation_amount": 0.1}}},
        }]}},
    }
    monkeypatch.setattr(live, "get_json", lambda url, **k: (payloads[url], "cache"))

    df, src = live.ssb_population("1506", years=2)
    assert src == "cache" and list(df["persons"]) == [32000.0, 32300.0]
    df, src = live.kartverket_place_names("Molde")
    assert src == "cache" and df.iloc[0]["name"] == "Molde"
    df, src = live.kartverket_addresses("Molde")
    assert src == "cache" and df.iloc[0]["address_text"] == "Storgata 1"
    df, src = live.met_locationforecast()
    assert src == "cache" and df.iloc[0]["air_temperature"] == 2.5
    assert "Europe/Oslo" in str(df["time"].dtype)
