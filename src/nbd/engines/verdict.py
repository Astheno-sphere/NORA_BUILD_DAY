"""Break-even surfaces: pre-solve a grid at home, look up offline at the table.

G6 straddle: a surface whose winner never changes carries no information and
must fail loudly, not render as a confident chart.

Provenance: the Qwen packet relayed 2026-12-04 referenced this module from
tests/test_gates.py (sweep/lookup/assert_straddle) but did not include its
source. This is Nordlys's minimal implementation of that tested API, written
2026-12-04 for branch absorb/qwen-v1. select_and_confirm (split-half post-selection fix) added 2026-12-06.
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

def _holm(pvals):
    """Holm step-down adjusted p-values (monotone enforced)."""
    p = np.asarray(pvals, dtype=float)
    order = np.argsort(p)
    adj = np.empty_like(p)
    running = 0.0
    m = len(p)
    for rank, idx in enumerate(order):
        running = max(running, (m - rank) * p[idx])
        adj[idx] = min(running, 1.0)
    return adj


def select_and_confirm(costs, seed=0, n_boot=2000, alpha=0.05):
    """Split-half post-selection fix for option choice under scenarios.

    costs: DataFrame, index=scenario, columns=options, values=cost (lower wins).
    Half the scenarios select the winner (lowest mean cost); the untouched
    half confirms it with a paired bootstrap CI on (winner - each rival),
    Holm-adjusted across rivals. Returns dict with winner, per-rival
    {diff, ci_lo, ci_hi, p_adj, confirmed} and the split sizes.
    The v1 defect this fixes: idxmin and CI on the same scenarios.
    """
    df = costs.dropna()
    if len(df) < 8 or df.shape[1] < 2:
        raise ValueError("need >=8 scenarios and >=2 options")
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(df))
    sel = df.iloc[idx[: len(df) // 2]]
    conf = df.iloc[idx[len(df) // 2:]]
    winner = sel.mean().idxmin()
    rivals = [c for c in df.columns if c != winner]
    raw_p, rows = [], {}
    for r in rivals:
        d = (conf[winner] - conf[r]).to_numpy(dtype=float)
        boots = np.array([rng.choice(d, size=len(d), replace=True).mean() for _ in range(n_boot)])
        lo, hi = np.quantile(boots, [alpha / 2, 1 - alpha / 2])
        p = float(np.mean(boots >= 0)) if d.mean() < 0 else float(np.mean(boots <= 0))
        p = max(p, 1.0 / (n_boot + 1))  # bootstrap resolution floor, never p=0
        raw_p.append(p)
        rows[r] = {"diff": float(d.mean()), "ci_lo": float(lo), "ci_hi": float(hi)}
    for r, pa in zip(rivals, _holm(raw_p)):
        rows[r]["p_adj"] = float(pa)
        rows[r]["confirmed"] = bool(rows[r]["ci_hi"] < 0 and pa < alpha)
    return {"winner": winner, "n_select": len(sel), "n_confirm": len(conf), "rivals": rows}
