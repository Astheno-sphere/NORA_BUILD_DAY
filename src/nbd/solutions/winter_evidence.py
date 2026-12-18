"""Observed winter-maintenance evidence, separated from simulated cost arithmetic.

This module does not recommend treatment, validate official regulations, control
equipment, or establish a causal saving. Even its most favourable result is a
review candidate based on caller-supplied, independently reviewed pilot records.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from math import sqrt
from typing import Literal

import numpy as np
import pandas as pd
from scipy.stats import t

PAIR_TEXT = (
    "pair_id", "block_id", "reference_observation_id", "candidate_observation_id",
    "matched_context_ref", "rule_version",
)
PAIR_NUMERIC = (
    "reference_lane_km", "candidate_lane_km", "reference_cost_nok",
    "candidate_cost_nok", "reference_measured_friction", "candidate_measured_friction",
    "reference_friction_uncertainty", "candidate_friction_uncertainty",
)
PAIR_BOOL = ("reference_service_met", "candidate_service_met")
PAIR_COLUMNS = PAIR_TEXT + PAIR_NUMERIC + PAIR_BOOL
MIN_BLOCKS = 20  # Conservative screening floor, not a power calculation.


def _nonblank(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def require_text(frame: pd.DataFrame, columns: tuple[str, ...]) -> None:
    for name in columns:
        if not frame[name].map(_nonblank).all():
            raise ValueError(f"{name}: expected non-empty, trimmed text")


def require_numeric(frame: pd.DataFrame, columns: tuple[str, ...]) -> None:
    for name in columns:
        series = frame[name]
        if (not pd.api.types.is_numeric_dtype(series)
                or pd.api.types.is_bool_dtype(series)
                or pd.api.types.is_complex_dtype(series)):
            raise ValueError(f"{name}: expected real numbers")
        values = series.to_numpy(dtype=float, na_value=np.nan)
        if not np.isfinite(values).all():
            raise ValueError(f"{name}: missing or non-finite values")


def require_columns(frame: pd.DataFrame, columns: tuple[str, ...]) -> None:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("non-empty pandas DataFrame required")
    if not frame.columns.is_unique:
        raise ValueError("duplicate column names")
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f"missing columns: {', '.join(sorted(missing))}")


def validate_pairs(pairs: pd.DataFrame) -> pd.DataFrame:
    """Validate measurement schema, exposure and disjoint observation identity.

    Blocks and matching are defined prospectively in the caller's reviewed study
    protocol; this function cannot establish their independence or authenticity.
    """
    require_columns(pairs, PAIR_COLUMNS)
    e = pairs.loc[:, list(PAIR_COLUMNS)].copy()
    require_text(e, PAIR_TEXT)
    require_numeric(e, PAIR_NUMERIC)
    for name in PAIR_NUMERIC:
        e[name] = e[name].astype(float)  # avoid integer overflow in outcome differences
    for name in PAIR_BOOL:
        if not e[name].map(lambda x: isinstance(x, (bool, np.bool_))).all():
            raise ValueError(f"{name}: expected booleans, not truthy strings")
    ids = pd.concat([e["reference_observation_id"], e["candidate_observation_id"]])
    if not e["pair_id"].is_unique or not ids.is_unique:
        raise ValueError("pairs and observations must not be reused")
    if e["matched_context_ref"].duplicated().any():
        raise ValueError("matching evidence reference reused across pairs")
    if (e[["reference_lane_km", "candidate_lane_km"]] <= 0).any().any():
        raise ValueError("lane-km exposure must be positive")
    if not np.array_equal(e["reference_lane_km"].to_numpy(float),
                          e["candidate_lane_km"].to_numpy(float)):
        raise ValueError("paired lanes must have equal measured exposure")
    outcomes = ["reference_cost_nok", "candidate_cost_nok",
                "reference_measured_friction", "candidate_measured_friction"]
    if (e[outcomes] < 0).any().any():
        raise ValueError("cost and friction measurement must be nonnegative")
    if (e[["reference_friction_uncertainty", "candidate_friction_uncertainty"]] <= 0).any().any():
        raise ValueError("positive documented measurement uncertainty bounds required")
    if e["rule_version"].nunique() != 1:
        raise ValueError("one approved rule version per study evaluation")
    return e.sort_values("pair_id").reset_index(drop=True)


def paired_ledger_sha256(pairs: pd.DataFrame) -> str:
    """Hash canonical validated scientific fields, independent of row/index order.

    This is data identity, not authentication. Raw-source and custody references
    must be retained separately by the study owner.
    """
    e = validate_pairs(pairs)
    records = []
    for row in e.to_dict(orient="records"):
        records.append({**{k: row[k] for k in PAIR_TEXT},
                        **{k: float(row[k]) for k in PAIR_NUMERIC},
                        **{k: bool(row[k]) for k in PAIR_BOOL}})
    encoded = json.dumps(records, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return sha256(encoded).hexdigest()


@dataclass(frozen=True)
class StudyEvidence:
    """References asserted by caller; independent review remains mandatory."""

    origin: Literal["observed_pilot", "simulation", "synthetic"]
    design: Literal["randomized_matched_blocks", "observational", "simulation"]
    dataset_sha256: str
    source_ref: str
    protocol_ref: str
    rule_version: str
    rule_approval_ref: str
    pairing_review_ref: str
    friction_measurement_ref: str
    cost_measurement_ref: str
    independence_review_ref: str


@dataclass(frozen=True)
class StudyResult:
    status: Literal["abstain", "review_candidate"]
    reason: str
    operational_use_allowed: bool = field(default=False, init=False)
    n_pairs: int = 0
    n_blocks: int = 0
    mean_friction_difference: float | None = None
    conservative_mean_friction_difference: float | None = None
    lower_friction_difference: float | None = None
    mean_cost_difference_nok_per_lane_km: float | None = None
    lower_cost_difference_nok_per_lane_km: float | None = None
    dataset_sha256: str | None = None


def _lower_bound(block_means: np.ndarray) -> tuple[float, float]:
    """Bonferroni 97.5% one-sided t bound per endpoint (joint nominal 95%).

    Validity requires independent, prospectively defined blocks and a suitable
    sampling distribution. Equal block weighting, not an estimate of total
    contract savings. No extrapolation to unobserved contract areas.
    """
    mean = float(block_means.mean())
    se = float(block_means.std(ddof=1) / sqrt(len(block_means)))
    lower = mean - float(t.ppf(0.975, len(block_means) - 1)) * se
    if not np.isfinite([mean, lower]).all():
        raise ValueError("non-finite study estimate")
    return mean, lower


def evaluate_paired_study(pairs: pd.DataFrame, evidence: StudyEvidence) -> StudyResult:
    """Screen *measured* reference and candidate outcomes, never predict dosage.

    The candidate and reference must be distinct observed interventions from a
    reviewed randomized matched-block pilot, not a computed counterfactual.
    Statistical bounds and per-observation service flags cannot substitute for
    independent road-safety approval or validate future performance.
    """
    if not isinstance(evidence, StudyEvidence):
        return StudyResult("abstain", "study evidence required")
    if evidence.origin != "observed_pilot":
        return StudyResult("abstain", "simulated or synthetic data cannot establish measured outcomes")
    if evidence.design != "randomized_matched_blocks":
        return StudyResult("abstain", "reviewed paired randomized design required for this screen")
    if not isinstance(pairs, pd.DataFrame):
        return StudyResult("abstain", "study ledger required")
    if pairs.attrs.get("data_origin") in ("synthetic", "simulation"):
        return StudyResult("abstain", "ledger explicitly marked synthetic or simulation")
    references = (evidence.source_ref, evidence.protocol_ref, evidence.rule_version,
                  evidence.rule_approval_ref, evidence.pairing_review_ref,
                  evidence.friction_measurement_ref, evidence.cost_measurement_ref,
                  evidence.independence_review_ref)
    if not all(map(_nonblank, references)):
        return StudyResult("abstain", "missing study or rule approval reference")
    try:
        e = validate_pairs(pairs)
        digest = paired_ledger_sha256(e)
        if digest != evidence.dataset_sha256:
            return StudyResult("abstain", "dataset hash mismatch")
        if not e["rule_version"].eq(evidence.rule_version).all():
            return StudyResult("abstain", "rule version mismatch")
        n, blocks = len(e), e["block_id"].nunique()
        counts = {"n_pairs": n, "n_blocks": blocks, "dataset_sha256": digest}
        if blocks < MIN_BLOCKS:
            return StudyResult("abstain", "insufficient independent blocks for screening", **counts)
        if not e[list(PAIR_BOOL)].all().all():
            return StudyResult("abstain", "approved service outcome not satisfied in every observed pair", **counts)
        # Screen against any measured friction deterioration as well as uncertainty
        # of the mean. Do not relax a service requirement to trade safety for cost.
        e["friction_difference"] = e["candidate_measured_friction"] - e["reference_measured_friction"]
        e["conservative_friction_difference"] = (
            e["friction_difference"] - e["reference_friction_uncertainty"]
            - e["candidate_friction_uncertainty"]
        )
        if (e["conservative_friction_difference"] < 0).any():
            return StudyResult("abstain", "friction deterioration cannot be excluded within measurement uncertainty", **counts)
        e["cost_difference"] = ((e["reference_cost_nok"] - e["candidate_cost_nok"])
                                / e["reference_lane_km"])
        if not np.isfinite(e[["friction_difference", "conservative_friction_difference", "cost_difference"]].to_numpy()).all():
            return StudyResult("abstain", "non-finite outcome difference", **counts)
        block = e.groupby("block_id")[["friction_difference", "conservative_friction_difference", "cost_difference"]].mean()
        fm = float(block["friction_difference"].mean())
        fcm, fl = _lower_bound(block["conservative_friction_difference"].to_numpy())
        cm, cl = _lower_bound(block["cost_difference"].to_numpy())
        estimate = dict(**counts, mean_friction_difference=fm,
                        conservative_mean_friction_difference=fcm, lower_friction_difference=fl,
                        mean_cost_difference_nok_per_lane_km=cm, lower_cost_difference_nok_per_lane_km=cl)
        if fl < 0 or cl <= 0:
            return StudyResult("abstain", "uncertainty does not support both outcome objectives", **estimate)
        return StudyResult("review_candidate",
                           "paired evidence warrants independent scientific and safety review only",
                           **estimate)
    except (ValueError, TypeError, OverflowError, ArithmeticError) as ex:
        return StudyResult("abstain", f"invalid study ledger: {ex}")
