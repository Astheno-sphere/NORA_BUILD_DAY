"""Data loop: Pandera contracts, timestamped Parquet snapshots and drift alerts."""
import os

os.environ["NBD_OFFLINE"] = "1"

import pandas as pd
import pytest

from nbd import contracts
from nbd.connectors import live, synthetic as syn


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path))
    return tmp_path


def test_contract_validation_writes_timestamped_parquet(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    df = pd.DataFrame({
        "time": pd.date_range("2025-12-01", periods=48, freq="h", tz="Europe/Oslo"),
        "nok_per_kwh": [0.5 + 0.01 * i for i in range(48)],
    })
    clean = contracts.validate_and_store("spot_prices", df, "cache", "test")
    assert len(clean) == 48
    st = contracts.status()
    meta = st["contracts"]["spot_prices"]
    assert meta["last_source"] == "cache"
    assert meta["rows"] == 48
    assert meta["last_validated_utc"].endswith("Z")
    assert meta["latest_snapshot"].endswith(".parquet")
    assert "time" in meta["columns"] and "nok_per_kwh" in meta["columns"]
    snap = contracts.load_latest_frame("spot_prices")
    assert snap is not None and len(snap) == 48
    assert pd.api.types.is_datetime64_any_dtype(snap["time"])
    assert st["drift_count"] == 0


def test_contract_violation_fails_loudly_and_is_recorded(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    bad = pd.DataFrame({
        "time": pd.date_range("2025-12-01", periods=3, freq="h", tz="Europe/Oslo"),
        "nok_per_kwh": [999.0, 1.0, 2.0],
    })
    with pytest.raises(contracts.ContractError):
        contracts.validate_and_store("spot_prices", bad, "live", "test")
    events = contracts.drift_events()
    assert events and events[-1]["kind"] == "violation"
    assert events[-1]["contract"] == "spot_prices"
    assert contracts.load_latest_frame("spot_prices") is None

    missing = pd.DataFrame({"time": pd.date_range("2025-12-01", periods=2, freq="h", tz="Europe/Oslo")})
    with pytest.raises(contracts.ContractError, match="missing column"):
        contracts.validate_frame("spot_prices", missing)


def test_schema_drift_alert_on_new_column(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    df = pd.DataFrame({
        "time": pd.date_range("2025-12-01", periods=24, freq="h", tz="Europe/Oslo"),
        "nok_per_kwh": [0.5] * 24,
    })
    contracts.validate_and_store("spot_prices", df, "live", "test")
    changed = df.assign(region="NO1")
    contracts.validate_and_store("spot_prices", changed, "live", "test")
    events = contracts.drift_events()
    assert events and events[-1]["kind"] == "drift"
    assert "added ['region']" in events[-1]["detail"]
    assert contracts.load_latest_frame("spot_prices").shape[1] == 3


def test_connector_wrapper_validates_and_snapshots_live_payload(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    rows = [{"time_start": f"2026-12-01T{h:02d}:00:00+01:00", "NOK_per_kWh": 0.5 + h / 100}
            for h in range(24)]
    monkeypatch.setattr(live, "get_json", lambda *a, **k: (rows, "cache"))
    df, src = live.spot_prices("2026-12-01", days=1)
    assert src == "cache" and len(df) == 24
    meta = contracts.status()["contracts"]["spot_prices"]
    assert meta["last_source"] == "cache" and meta["rows"] == 24
    assert contracts.load_latest_frame("spot_prices") is not None


def test_nvdb_540_and_road_segment_contracts_accept_synthetic_shapes():
    vol = contracts.validate_and_store("nvdb_traffic_volumes", syn.traffic_volumes(n=20), "synthetic")
    assert {"Vegnummer", "Strekning", "Fra meter", "Til meter", "ÅDT, total"}.issubset(vol.columns)
    road = contracts.validate_and_store("road_segments", syn.road_segments(n=20), "synthetic")
    assert {"segment_id", "aadt", "accidents_5y"}.issubset(road.columns)
    ais = contracts.validate_frame("barentswatch_ais", pd.DataFrame(columns=live.AIS_COLUMNS))
    assert len(ais) == 0
