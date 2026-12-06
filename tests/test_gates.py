"""Gate tests for the absorbed Qwen packet (regret / verdict / report).

Provenance: relayed by Arshad 2026-12-04. One fix by Nordlys on branch
absorb/qwen-v1: test_crossing_probability asserted np.diff(p) < 0, but
P(value > limit) increases as the prediction rises toward the limit, so the
correct assertion is diff > 0. Not executed on the VM; GitHub CI is the executor.
"""
import os, time
os.environ["NBD_OFFLINE"] = "1"
import numpy as np, pandas as pd, pytest
from nbd.engines.regret import crossing_probability, conformal_band, soc_check
from nbd.engines.verdict import sweep, lookup, assert_straddle
from nbd.report import Report, Refused, brief_html, GATES


def test_oracle_is_never_beaten():
    from nbd.engines.regret import Loop, ladder
    truth = np.array([100., 140., 90., 160.])
    lp = Loop(truth, {"model": truth + 10},
              lambda f: {"charge": np.zeros(4), "discharge": np.zeros(4)},
              lambda p, t: {"cost": np.clip(t - 130, 0, None) * 60})
    lad = ladder(lp)
    assert lad.loc["oracle", "regret_vs_oracle"] == 0
    assert (lad["regret_vs_oracle"] >= -1e-9).all()


def test_soc_check_catches_an_infeasible_plan():
    bad = {"charge": [0.0], "discharge": [1000.0]}
    assert soc_check(bad, cap_kwh=100)


def test_conformal_covers_at_least_nominal():
    rng = np.random.default_rng(0)
    res = rng.normal(0, 1, 400)
    p = rng.normal(0, 1, 400)
    lo, hi = conformal_band(p, res, alpha=0.1)
    obs = p + rng.normal(0, 1, 400)
    assert np.mean((obs >= lo) & (obs <= hi)) >= 0.85


def test_crossing_probability_monotone_and_bounded():
    res = np.random.default_rng(1).normal(0, 10, 200)
    p = crossing_probability(np.array([90., 100., 110.]), res, 100.)
    assert (np.diff(p) > 0).all() and p.min() > 0 and p.max() <= 1


def test_surface_must_straddle():
    flat = sweep(lambda a: {"y": 1.0}, {"a": [1, 2, 3]})
    with pytest.raises(ValueError):
        assert_straddle(flat, "y")
    ok = sweep(lambda a: {"y": float(a > 2)}, {"a": [1, 2, 3]})
    assert assert_straddle(ok, "y")
    assert lookup(ok, {"a": 2.6}, "y")["value"] == 1.0


def test_report_refuses_missing_gates_and_orphans():
    r = Report("t", "T").add("k", 1.0, "NOK", "src").gate("G0_card", True)
    with pytest.raises(Refused):
        r.build()
    with pytest.raises(Refused):
        Report("t2", "T").add("k", 1.0, "NOK", "")


def test_brief_is_offline_and_under_two_seconds():
    r = Report("t3", "T", "synthetic").add("k", 1.0, "NOK", "src")
    for g in GATES:
        r.gate(g, True)
    t0 = time.perf_counter()
    h = brief_html(r.build())
    assert (time.perf_counter() - t0) < 2.0
    assert "http" not in h.replace("http-equiv", "")   # no external asset, opens from disk
    # Structural assertions: a corrupted/empty brief must FAIL here, not pass.
    assert h.startswith("<!doctype html>") and "<table" in h and "1" in h
    assert "synthetic" in h  # provenance label must survive into the brief

def test_select_and_confirm_picks_true_winner_on_held_out_half():
    from nbd.engines.verdict import select_and_confirm
    rng = np.random.default_rng(3)
    base = rng.normal(100, 5, 60)
    costs = pd.DataFrame({"good": base, "bad": base + rng.normal(4, 1, 60), "mid": base + rng.normal(2, 1, 60)})
    out = select_and_confirm(costs, seed=1)
    assert out["winner"] == "good"
    assert out["n_select"] + out["n_confirm"] == 60
    assert out["rivals"]["bad"]["confirmed"] and out["rivals"]["bad"]["p_adj"] >= 1 / 2001


def test_select_and_confirm_rejects_tiny_input():
    from nbd.engines.verdict import select_and_confirm
    with pytest.raises(ValueError):
        select_and_confirm(pd.DataFrame({"a": [1.0], "b": [2.0]}))

