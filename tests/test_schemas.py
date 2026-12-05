"""Schema boundary tests: good frames pass, broken frames fail loudly."""
import os
os.environ["NBD_OFFLINE"] = "1"
import pandas as pd, pytest
import pandera.errors as pa_errors
from nbd.schemas import validate_temperature, validate_spot_prices


def test_temperature_schema_accepts_real_shape():
    df = pd.DataFrame({"time": pd.date_range("2026-11-01", periods=3, freq="h", tz="Europe/Oslo"),
                       "air_temperature": [1.0, 2.0, 3.0]})
    validate_temperature(df)


def test_temperature_schema_rejects_impossible_values():
    df = pd.DataFrame({"time": pd.date_range("2026-11-01", periods=2, freq="h", tz="Europe/Oslo"),
                       "air_temperature": [500.0, 2.0]})
    with pytest.raises(pa_errors.SchemaErrors):
        validate_temperature(df)


def test_spot_schema_accepts_and_rejects():
    ok = pd.DataFrame({"time_start": pd.date_range("2026-11-01", periods=2, freq="h", tz="Europe/Oslo"),
                       "price_nok_per_kwh": [1.2, 0.9]})
    validate_spot_prices(ok)
    bad = ok.copy(); bad["price_nok_per_kwh"] = [999.0, 1.0]
    with pytest.raises(pa_errors.SchemaErrors):
        validate_spot_prices(bad)
