"""L1 canonical schemas (Pandera): a changed API fails loudly here,
not silently downstream. Validated at the connector boundary.
Adopted 2026-12-06 (schema-first pattern, DG ai-output-validation).
"""
from __future__ import annotations
import pandera.pandas as pa
from pandera.typing import Series
import pandas as pd


class Temperature(pa.DataFrameModel):
    time: Series[pd.DatetimeTZDtype] = pa.Field(coerce=True)
    air_temperature: Series[float] = pa.Field(ge=-60, le=60, nullable=True)

    class Config:
        strict = False
        coerce = True


class SpotPrices(pa.DataFrameModel):
    time_start: Series[pd.DatetimeTZDtype] = pa.Field(coerce=True)
    price_nok_per_kwh: Series[float] = pa.Field(ge=-5, le=100, nullable=True)

    class Config:
        strict = False
        coerce = True


def validate_temperature(df):
    return Temperature.validate(df, lazy=True)


def validate_spot_prices(df):
    return SpotPrices.validate(df, lazy=True)
