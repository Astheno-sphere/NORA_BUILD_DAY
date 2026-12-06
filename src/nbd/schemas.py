"""L1 canonical schemas (Pandera): a changed API fails loudly here,
not silently downstream. Validated at the connector boundary.
Adopted 2026-12-06 (schema-first pattern, DG ai-output-validation).
Tz-awareness is enforced in the validate_* wrappers before Pandera
(coerce=True would strip tz inside the model check).
"""
from __future__ import annotations
import pandera.pandas as pa
from pandera.typing import Series
import pandas as pd


class Temperature(pa.DataFrameModel):
    time: Series[pd.Timestamp]
    air_temperature: Series[float] = pa.Field(ge=-60, le=60, nullable=True)

    class Config:
        strict = False
        coerce = True


class SpotPrices(pa.DataFrameModel):
    time_start: Series[pd.Timestamp]
    price_nok_per_kwh: Series[float] = pa.Field(ge=-5, le=100, nullable=True)

    class Config:
        strict = False
        coerce = True


def _require_tz(df, col):
    if col in df and getattr(df[col].dtype, "tz", None) is None:
        raise ValueError(f"{col} must be tz-aware, got {df[col].dtype}")


def validate_temperature(df):
    _require_tz(df, "time")
    return Temperature.validate(df, lazy=True)


def validate_spot_prices(df):
    _require_tz(df, "time_start")
    return SpotPrices.validate(df, lazy=True)
