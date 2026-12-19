import json

import pytest

from nbd.core import telemetry
from nbd.engines import manual_rules as mr


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_OFFLINE", "1")
    from nbd import config
    if hasattr(config.settings, "cache_clear"):
        config.settings.cache_clear()


def _rules():
    ex = mr.extract(mr.ingest(mr.FIXTURE), doc="fx", origin="synthetic fixture")
    return ex.rules


def test_extract_cites_pages_and_labels_fixture():
    out = mr.extract_path()
    assert out["origin"] == "synthetic fixture"
    assert len(out["rules"]) == 6 and not out["refused"]
    assert {r["page"] for r in out["rules"]} == {1, 2}
    assert all(r["quote"] and r["chunk_sha"] for r in out["rules"])


def test_citation_gate_refuses_forged_quote_and_wrong_page():
    chunks = mr.ingest(mr.FIXTURE)
    by_sha = {c.sha: c for c in chunks}
    good = _rules()[0]
    assert mr.verify(good, by_sha)[0]
    forged = mr.Rule(**{**good.as_dict(), "quote": "Spread 99 g/m2 brine always."})
    assert not mr.verify(forged, by_sha)[0]
    wrong_page = mr.Rule(**{**good.as_dict(), "page": 2})
    assert not mr.verify(wrong_page, by_sha)[0]
    nocite = mr.Rule(**{**good.as_dict(), "doc": ""})
    assert mr.verify(nocite, by_sha)[1] == "missing citation"


def test_apply_acts_with_citation_and_abstains_outside_coverage():
    rules = _rules()
    act = mr.apply(rules, -5, "wet")
    assert act["decision"] == "act" and act["material"] == "prewetted_salt" and act["dose_g_m2"] == 12.0
    assert act["citations"][0]["page"] == 1
    assert mr.apply(rules, 15, None)["decision"] == "abstain"


def test_prohibition_blocks_material_and_cold_uses_sand():
    rules = _rules()
    cold = mr.apply(rules, -10, None)
    assert cold["material"] == "sand" and cold["dose_g_m2"] == 150.0
    assert mr.apply(rules, -14, "ice")["material"] == "sand"


def test_outcomes_update_posterior_and_rank():
    rules = _rules()
    rid = mr.apply(rules, -5, "snow")["rule_id"]
    assert mr.posterior(rid) == (0.5, 0)
    for _ in range(4):
        mr.record_outcome(rid, False)
    p, n = mr.posterior(rid)
    assert n == 4 and p < 0.2


def test_telemetry_span_and_summary():
    with telemetry.span("unit.work", k=1):
        pass
    with pytest.raises(ValueError):
        with telemetry.span("unit.work"):
            raise ValueError("x")
    telemetry.count("unit.counter", 3)
    s = telemetry.summary()
    assert s["spans"]["unit.work"]["calls"] == 2 and s["spans"]["unit.work"]["errors"] == 1
    assert s["counters"]["unit.counter"] == 3


def test_cli_manual_json(capsys):
    from nbd.cli import main
    assert main(["manual", "--temp", "-5", "--surface", "snow"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "act"
