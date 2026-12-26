import pandas as pd
import pytest

from nbd.solutions import fusen


@pytest.mark.parametrize("start,hours", [("2023-03-26", 23), ("2023-10-29", 25), ("2023-06-01", 24)])
def test_matched_window(monkeypatch, start, hours):
    monkeypatch.setattr(fusen.live, "pv_production", lambda *a, **k: (None, "synthetic"))
    monkeypatch.setattr(fusen.live, "spot_prices", lambda *a, **k: (None, "synthetic"))
    result = fusen.run(start=start, days=1, wear_nok_per_kwh=.25)
    k = result.kpis
    assert len(result.table) == hours
    assert k["net_saving_nok_window"] == pytest.approx(k["saving_nok_window"] - .25*k["discharged_kwh"])
    assert "saving_nok_per_year_est" not in k


def test_alignment():
    times = pd.date_range("2023-06-01", periods=2, freq="h", tz="Europe/Oslo")
    frame = pd.DataFrame({"time": times[::-1], "load": [3., 2.]})
    assert list(fusen._aligned(frame, "load", times)) == [2., 3.]
    for broken in [frame.iloc[:1], pd.concat([frame, frame])]:
        with pytest.raises(ValueError):
            fusen._aligned(broken, "load", times)


def test_replacement():
    cash = fusen.lifecycle([110, 131], 100, 0, .1, [0, 10])
    assert cash.cumulative_npv_nok.iloc[-1] == pytest.approx(100.)
