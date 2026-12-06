"""L1 canonical schemas (Pandera): a changed API fails loudly here,
not silently downstream. Validated at the connector boundary.
Adopted 2026-12-06 (schema-first pattern, DG ai-output-validation).
Fixed 2026-12-06: DatetimeTZDtype cannot be instantiated without a tz;
timestamps are typed as Timestamp with an explicit tz check instead.
"""
from __future__ import annotations
import pandera.pandas as pa
from pandera.typing import Series
import pandas as pd


def _tz_aware(s: Series) -> bool:
    return getattr(s.dtype, "tz", None) is not None


class Temperature(pa.DataFrameModel):
    time: Series[pd.Timestamp] = pa.Field(checks=pa.Check(_tz_aware, error="time must be tz-aware"))
    air_temperature: Series[float] = pa.Field(ge=-60, le=60, nullable=True)

    class Config:
        strict = False
        coerce = True


class SpotPrices(pa.DataFrameModel):
    time_start: Series[pd.Timestamp] = pa.Field(checks=pa.Check(_tz_aware, error="time_start must be tz-aware"))
    price_nok_per_kwh: Series[float] = pa.Field(ge=-5, le=100, nullable=True)

    class Config:
        strict = False
        coerce = True


def validate_temperature(df):
    return Temperature.validate(df, lazy=True)


def validate_spot_prices(df):
    return SpotPrices.validate(df, lazy=True)
