"""Battle tests: the whole demo surface, offline, against an empty cache.

Contract under test (the venue promise):
1. Every demo runs with NBD_OFFLINE=1 and no cache (synthetic fallback),
   inside the 60 s table-speed budget.
2. No demo claims live/cache data it did not get: data_source must say
   synthetic when the cache is empty.
3. With a seeded cache the same demo flips its label to cache.
GitHub CI is the executor; these tests never touch the network.
"""
import os, time
os.environ["NBD_OFFLINE"] = "1"
import numpy as np, pandas as pd, pytest
from nbd.provenance import input_label, overall_level
from nbd.solutions import SOLUTIONS


@pytest.mark.parametrize("name", sorted(SOLUTIONS))
def test_demo_runs_offline_within_budget(name):
    t0 = time.perf_counter()
    r = SOLUTIONS[name]()
    assert time.perf_counter() - t0 < 60.0
    assert r.kpis, f"{name} produced no KPIs"
    assert all(np.isfinite(v) for v in r.kpis.values()), f"{name} has non-finite KPI"


@pytest.mark.parametrize("name", sorted(SOLUTIONS))
def test_demo_never_claims_live_on_empty_cache(name, tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path))
    r = SOLUTIONS[name]()
    src = r.data_source.lower()
    assert "live" not in src.replace("synthetic", ""), f"{name} claims live on empty cache: {r.data_source}"
    assert r.data_inputs, f"{name} has no per-input provenance"
    assert r.data_source == input_label(r.data_inputs)
    assert all(i["level"] == "synthetic" for i in r.data_inputs), f"{name} claims real data on empty cache: {r.data_inputs}"
    assert overall_level(r.data_inputs) == "synthetic"


def test_glitre_labels_cache_when_temperature_comes_from_cache(monkeypatch):
    from nbd.connectors import live
    frame = pd.DataFrame({
        "time": pd.date_range("2026-10-20", periods=24 * 42, freq="h", tz="UTC").tz_convert("Europe/Oslo"),
        "air_temperature": np.linspace(-2, 8, 24 * 42),
    })
    monkeypatch.setattr(live, "temperature", lambda *a, **k: (frame, "cache"))
    r = SOLUTIONS["glitre"]()
    assert "temperature:cache" in r.data_source
