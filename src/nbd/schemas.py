"""L1 canonical schemas (Pandera): a changed API fails loudly here,
not silently downstream. Validated at the connector boundary.
Adopted 2026-12-06 (schema-first pattern, DG ai-output-validation).
Timestamps typed as Timestamp with a model-level tz-aware check that
accepts Series, DataFrame or scalar input (pandera may call either way).
"""
from __future__ import annotations
import pandera.pandas as pa
from pandera.typing import Series
import pandas as pd


def _tz_aware(obj) -> bool:
    dtype = getattr(obj, "dtype", None)
    if dtype is not None:
        return getattr(dtype, "tz", None) is not None
    if isinstance(obj, pd.DataFrame):
        return all(getattr(c.dtype, "tz", None) is not None for c in obj.select_dtypes(include=["datetime"]))
    return getattr(obj, "tzinfo", None) is not None


class Temperature(pa.DataFrameModel):
    time: Series[pd.Timestamp]
    air_temperature: Series[float] = pa.Field(ge=-60, le=60, nullable=True)

    @pa.check("time")
    def _time_tz_aware(cls, obj) -> bool:
        return _tz_aware(obj)

    class Config:
        strict = False
        coerce = True


class SpotPrices(pa.DataFrameModel):
    time_start: Series[pd.Timestamp]
    price_nok_per_kwh: Series[float] = pa.Field(ge=-5, le=100, nullable=True)

    @pa.check("time_start")
    def _time_tz_aware(cls, obj) -> bool:
        return _tz_aware(obj)

    class Config:
        strict = False
        coerce = True


def validate_temperature(df):
    return Temperature.validate(df, lazy=True)


def validate_spot_prices(df):
    return SpotPrices.validate(df, lazy=True)
