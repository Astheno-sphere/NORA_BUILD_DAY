"""Movement study engine: codebook, movement metrics, rater reliability and sensor checks.

Company-agnostic. A coded sample has one row per movement with columns
``cycle_id, seq, code, duration_s, load_kg, posture_score, hand_travel_m``.
The taxonomy is a diagnostic for waste and ergonomic risk. It is not a pay metric.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MOVEMENT_CODES: dict[str, dict[str, str]] = {
    "assemble": {"label": "Assemble", "category": "value_added",
                 "definition": "Join or fasten parts that stay in the finished installation."},
    "position": {"label": "Position", "category": "necessary",
                 "definition": "Align a part to its final location before fastening."},
    "inspect": {"label": "Inspect", "category": "necessary",
                "definition": "Check a joint, torque, label or commissioning value."},
    "reach": {"label": "Reach", "category": "waste",
              "definition": "Move an empty hand to an object."},
    "grasp": {"label": "Grasp", "category": "waste",
              "definition": "Close the hand on an object or tool."},
    "move": {"label": "Move", "category": "waste",
             "definition": "Carry an object or tool between two points."},
    "release": {"label": "Release", "category": "waste",
                "definition": "Open the hand to let go of an object."},
    "hold": {"label": "Hold", "category": "waste",
             "definition": "Support an object without moving it."},
    "search": {"label": "Search", "category": "waste",
               "definition": "Look for a tool, part or instruction."},
    "wait": {"label": "Wait", "category": "waste",
             "definition": "Idle while another worker, lift or permit is not ready."},
    "rest": {"label": "Rest", "category": "waste",
             "definition": "Planned or unplanned recovery pause."},
}

CATEGORY_OF = {code: meta["category"] for code, meta in MOVEMENT_CODES.items()}
CATEGORIES = ("value_added", "necessary", "waste")
POSTURE_FACTOR = {1: 1.0, 2: 1.5, 3: 2.5, 4: 3.0}
KAPPA_MIN = 0.80
ICC_MIN = 0.90


def codebook() -> pd.DataFrame:
    """Return the movement taxonomy as a table for training and the coding manual."""
    return pd.DataFrame([
        {"code": code, "label": meta["label"], "category": meta["category"],
         "definition": meta["definition"]}
        for code, meta in MOVEMENT_CODES.items()
    ])


def motion_metrics(sample: pd.DataFrame) -> dict[str, float]:
    """Summarise a coded sample at cycle level. Each cycle is one installed panel or unit.

    Metrics:
      motion_waste_share = waste time / total time
      value_added_share = assemble time / total time
      awkward_share = time with posture_score >= 3 / total time
      handling_dose_per_panel = sum(load_kg * posture_factor) / cycles
      hand_travel_m_per_panel = sum(hand_travel_m) / cycles
    """
    if sample is None or sample.empty:
        raise ValueError("motion sample is empty")
    missing = {"code", "duration_s"} - set(sample.columns)
    if missing:
        raise ValueError(f"motion sample missing columns: {sorted(missing)}")
    unknown = sorted(set(sample["code"].astype(str)) - set(MOVEMENT_CODES))
    if unknown:
        raise ValueError(f"unknown movement codes: {unknown}")
    work = sample.copy()
    work["code"] = work["code"].astype(str)
    work["duration_s"] = pd.to_numeric(work["duration_s"], errors="coerce")
    if work["duration_s"].isna().any() or (work["duration_s"] <= 0).any():
        raise ValueError("duration_s must be positive and finite")
    category = work["code"].map(CATEGORY_OF)
    total = float(work["duration_s"].sum())
    cycles = int(work["cycle_id"].nunique()) if "cycle_id" in work.columns else 1
    cycles = max(cycles, 1)
    shares = {name: float(work.loc[category == name, "duration_s"].sum() / total) for name in CATEGORIES}

    if "posture_score" in work.columns:
        posture = pd.to_numeric(work["posture_score"], errors="coerce").fillna(1).astype(int).clip(1, 4)
    else:
        posture = pd.Series(1, index=work.index, dtype=int)
    awkward_share = float(work.loc[posture >= 3, "duration_s"].sum() / total)

    load = (pd.to_numeric(work["load_kg"], errors="coerce").fillna(0.0).clip(lower=0.0)
            if "load_kg" in work.columns else pd.Series(0.0, index=work.index))
    factors = posture.map(POSTURE_FACTOR).fillna(1.0)
    handling_dose = float((load * factors).sum() / cycles)

    travel = (pd.to_numeric(work["hand_travel_m"], errors="coerce").fillna(0.0).clip(lower=0.0)
              if "hand_travel_m" in work.columns else pd.Series(0.0, index=work.index))
    return {
        "cycles": float(cycles),
        "movements": float(len(work)),
        "movements_per_cycle": len(work) / cycles,
        "duration_s_per_cycle": total / cycles,
        "motion_waste_share": shares["waste"],
        "value_added_share": shares["value_added"],
        "necessary_share": shares["necessary"],
        "awkward_share": awkward_share,
        "handling_dose_per_panel": handling_dose,
        "hand_travel_m_per_panel": float(travel.sum() / cycles),
    }


def cohen_kappa(a, b) -> float:
    """Cohen's kappa for two paired categorical ratings."""
    a = pd.Series(a).astype(str).to_numpy()
    b = pd.Series(b).astype(str).to_numpy()
    if len(a) == 0 or len(a) != len(b):
        raise ValueError("paired ratings must be non-empty and equal length")
    labels = sorted(set(a) | set(b))
    index = {label: i for i, label in enumerate(labels)}
    matrix = np.zeros((len(labels), len(labels)), dtype=float)
    for x, y in zip(a, b):
        matrix[index[x], index[y]] += 1.0
    n = float(len(a))
    observed = float(np.trace(matrix) / n)
    expected = float((matrix.sum(axis=0) * matrix.sum(axis=1)).sum() / (n * n))
    if expected >= 1.0 - 1e-12:
        return 1.0 if observed >= 1.0 - 1e-12 else 0.0
    return float((observed - expected) / (1.0 - expected))


def icc_2_1(rater_a, rater_b=None) -> float:
    """ICC(2,1), two-way random effects, absolute agreement, single rater."""
    if rater_b is not None:
        x = np.column_stack([np.asarray(rater_a, float), np.asarray(rater_b, float)])
    else:
        x = np.asarray(rater_a, float)
    if x.ndim == 1:
        x = x[:, None]
    n, k = x.shape
    if n < 2 or k < 2:
        raise ValueError("ICC(2,1) needs at least 2 targets and 2 raters")
    if not np.isfinite(x).all():
        raise ValueError("ICC values must be finite")
    grand = float(x.mean())
    row_means = x.mean(axis=1)
    col_means = x.mean(axis=0)
    msr = float(k * ((row_means - grand) ** 2).sum() / (n - 1))
    msc = float(n * ((col_means - grand) ** 2).sum() / (k - 1))
    residual = x - row_means[:, None] - col_means[None, :] + grand
    mse = float((residual ** 2).sum() / ((n - 1) * (k - 1)))
    denominator = msr + (k - 1) * mse + k * (msc - mse) / n
    if abs(denominator) < 1e-12:
        return 1.0 if abs(msr - mse) < 1e-9 else 0.0
    return float((msr - mse) / denominator)


def reliability(sample: pd.DataFrame, rater_col: str = "rater") -> dict[str, float | bool | int]:
    """Compare two raters on the same coded rows: code agreement, kappa and ICC(2,1)."""
    needed = {"cycle_id", "seq", "code", "duration_s", rater_col}
    missing = needed - set(sample.columns)
    if missing:
        raise ValueError(f"reliability needs columns: {sorted(needed)}; missing {sorted(missing)}")
    raters = sorted(sample[rater_col].astype(str).unique())
    if len(raters) < 2:
        raise ValueError("reliability needs two raters")
    first, second = raters[:2]
    a = sample[sample[rater_col].astype(str) == first]
    b = sample[sample[rater_col].astype(str) == second]
    keys = ["cycle_id", "seq"]
    paired = a[keys + ["code", "duration_s"]].merge(
        b[keys + ["code", "duration_s"]], on=keys, suffixes=("_a", "_b"))
    if paired.empty:
        raise ValueError("raters share no coded rows")
    agreement = float((paired["code_a"].astype(str) == paired["code_b"].astype(str)).mean())
    kappa = cohen_kappa(paired["code_a"], paired["code_b"])
    icc = icc_2_1(paired["duration_s_a"].to_numpy(float), paired["duration_s_b"].to_numpy(float))
    return {
        "n_paired": int(len(paired)),
        "code_agreement": agreement,
        "kappa": kappa,
        "duration_icc": icc,
        "kappa_ok": bool(kappa >= KAPPA_MIN),
        "icc_ok": bool(icc >= ICC_MIN),
    }


def sensor_agreement(human, sensor) -> dict[str, float | int]:
    """Compare a sensor or pose estimate with human-coded values at the same units."""
    human = np.asarray(human, float).ravel()
    sensor = np.asarray(sensor, float).ravel()
    if len(human) != len(sensor):
        raise ValueError("human and sensor series must have equal length")
    mask = np.isfinite(human) & np.isfinite(sensor)
    n = int(mask.sum())
    if n == 0:
        raise ValueError("no finite paired values")
    h, s = human[mask], sensor[mask]
    diff = s - h
    denom = float(np.mean(np.abs(h)))
    relative_mae = float(np.mean(np.abs(diff)) / denom * 100.0) if denom > 1e-12 else 0.0
    if n >= 2 and np.std(h) > 1e-12 and np.std(s) > 1e-12:
        corr = float(np.corrcoef(h, s)[0, 1])
    else:
        corr = 1.0 if np.allclose(h, s) else 0.0
    return {
        "n": n,
        "bias": float(diff.mean()),
        "mae": float(np.mean(np.abs(diff))),
        "rmse": float(np.sqrt(np.mean(diff ** 2))),
        "relative_mae_pct": relative_mae,
        "corr": corr,
    }
