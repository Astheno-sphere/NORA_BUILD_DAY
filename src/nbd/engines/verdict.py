"""Break-even surfaces: pre-solve a grid at home, look up offline at the table.

G6 straddle: a surface whose winner never changes carries no information and
must fail loudly, not render as a confident chart.

Provenance: the Qwen packet relayed 2026-12-04 referenced this module from
tests/test_gates.py (sweep/lookup/assert_straddle) but did not include its
source. This is Nordlys's minimal implementation of that tested API, written
2026-12-04 for branch absorb/qwen-v1. select_and_confirm (split-half
post-selection fix) is NOT included here; it lands separately.
Not executed on the VM; GitHub CI is the executor.
"""
from __future__ import annotations
from itertools import product

import numpy as np
import pandas as pd


def sweep(fn, grid):
    """Evaluate fn(**point) -> dict over the Cartesian product of grid values.

    Returns a DataFrame with one row per grid point: grid columns + result keys.
    """
    keys = list(grid)
    rows = []
    for combo in product(*(grid[k] for k in keys)):
        point = dict(zip(keys, combo))
        rows.append({**point, **fn(**point)})
    return pd.DataFrame(rows)


def lookup(df, point, col):
    """Nearest grid point (normalised Euclidean distance on shared grid columns).

    Returns {"value": ..., **point_of_nearest_row}. Offline, no solver call.
    """
    cols = [c for c in point if c in df.columns]
    if not cols:
        raise KeyError(f"no grid columns from {list(point)} in surface {list(df.columns)}")
    scale = {}
    for c in cols:
        span = float(df[c].max() - df[c].min())
        scale[c] = span if span > 0 else 1.0
    dist = np.zeros(len(df))
    for c in cols:
        dist += ((df[c].astype(float) - float(point[c])) / scale[c]) ** 2
    row = df.iloc[int(np.argmin(dist))]
    return {"value": row[col], **{c: row[c] for c in cols}}


def assert_straddle(df, col):
    """G6: the surface must contain at least two distinct outcomes."""
    if df[col].nunique() < 2:
        raise ValueError(f"G6 straddle failed: {col!r} is constant across the surface")
    return True
