"""All ledger records here are fabricated fixtures, not observed pilot evidence."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from nbd.solutions.winter_evidence import (
    StudyEvidence, StudyResult, evaluate_paired_study, paired_ledger_sha256,
)


def fixture(n=24):
    rows = []
    for i in range(n):
        rows.append({
            "pair_id": f"pair-{i}", "block_id": f"block-{i}",
            "reference_observation_id": f"reference-{i}",
            "candidate_observation_id": f"candidate-{i}",
            "matched_context_ref": f"reviewed-context-fixture-{i}", "rule_version": "test-rules-v1",
            "reference_lane_km": 1., "candidate_lane_km": 1.,
            "reference_cost_nok": 100. + i, "candidate_cost_nok": 90. + i,
            "reference_measured_friction": .3, "candidate_measured_friction": .4,
            "reference_friction_uncertainty": .01, "candidate_friction_uncertainty": .01,
            "reference_service_met": True, "candidate_service_met": True,
        })
    pairs = pd.DataFrame(rows)
    # Exercise caller-asserted metadata for a positive-path simulation of the API.
    # These labels are not external proof of authenticity and cannot confer approval.
    evidence = StudyEvidence("observed_pilot", "randomized_matched_blocks", paired_ledger_sha256(pairs),
                             "source-fixture", "protocol-fixture", "test-rules-v1",
                             "rule-review-fixture", "pairing-review-fixture", "friction-fixture",
                             "cost-fixture", "independence-fixture")
    return pairs, evidence


def rehash(evidence, pairs):
    return replace(evidence, dataset_sha256=paired_ledger_sha256(pairs))


def test_positive_screen_only_recommends_independent_review_never_operation():
    pairs, evidence = fixture()
    result = evaluate_paired_study(pairs, evidence)
    assert result.status == "review_candidate"
    assert result.n_blocks == 24
    assert result.lower_friction_difference > 0
    assert result.lower_cost_difference_nok_per_lane_km > 0
    assert not result.operational_use_allowed


def test_hash_reproducible_under_row_order_and_sensitive_to_values():
    pairs, evidence = fixture()
    assert paired_ledger_sha256(pairs.iloc[::-1]) == evidence.dataset_sha256
    pairs.loc[0, "candidate_cost_nok"] -= 1
    assert paired_ledger_sha256(pairs) != evidence.dataset_sha256
    assert evaluate_paired_study(pairs, evidence).status == "abstain"


@pytest.mark.parametrize("changes", [
    {"origin": "synthetic"}, {"origin": "simulation"}, {"design": "observational"},
    {"rule_approval_ref": ""}, {"rule_version": "v99"}, {"independence_review_ref": ""},
])
def test_metadata_missing_or_unsupported_abstains(changes):
    pairs, evidence = fixture()
    assert evaluate_paired_study(pairs, replace(evidence, **changes)).status == "abstain"


def test_observation_reuse_not_counted_as_independent_evidence():
    pairs, evidence = fixture()
    pairs.loc[0, "candidate_observation_id"] = pairs.loc[1, "reference_observation_id"]
    with pytest.raises(ValueError, match="reused"):
        paired_ledger_sha256(pairs)
    assert evaluate_paired_study(pairs, evidence).status == "abstain"


def test_insufficient_independent_blocks():
    pairs, evidence = fixture()
    pairs["block_id"] = "single-block"
    assert evaluate_paired_study(pairs, rehash(evidence, pairs)).status == "abstain"


@pytest.mark.parametrize("column,value", [
    ("candidate_measured_friction", np.nan), ("reference_cost_nok", np.inf),
    ("candidate_lane_km", 2.), ("reference_friction_uncertainty", 0.),
    ("candidate_service_met", "false"), ("candidate_lane_km", 0.),
])
def test_invalid_schema_or_exposure_abstains(column, value):
    pairs, evidence = fixture()
    pairs[column] = value
    assert evaluate_paired_study(pairs, evidence).status == "abstain"


@pytest.mark.parametrize("column,value", [
    ("candidate_measured_friction", .3),  # within measurement uncertainty, not proven equivalent
    ("candidate_service_met", False),
    ("candidate_cost_nok", 1000.),
])
def test_poor_outcome_gates_even_if_dataset_hash_matches(column, value):
    pairs, evidence = fixture()
    pairs.loc[0, column] = value
    result = evaluate_paired_study(pairs, rehash(evidence, pairs))
    assert result.status == "abstain"
    assert not result.operational_use_allowed


def test_positive_mean_cost_not_enough_if_uncertainty_wide():
    pairs, evidence = fixture()
    pairs["candidate_cost_nok"] = pairs["reference_cost_nok"] + np.where(
        np.arange(len(pairs)) % 2, 30., -35.)
    result = evaluate_paired_study(pairs, rehash(evidence, pairs))
    assert result.mean_cost_difference_nok_per_lane_km > 0
    assert result.lower_cost_difference_nok_per_lane_km < 0
    assert result.status == "abstain"


def test_insufficient_measurements_and_synthetic_marking_abstain():
    pairs, evidence = fixture()
    pairs.attrs["data_origin"] = "synthetic"
    assert evaluate_paired_study(pairs, evidence).status == "abstain"
    assert evaluate_paired_study(None, evidence).status == "abstain"


def test_result_cannot_be_constructed_as_operationally_allowed():
    with pytest.raises(TypeError):
        StudyResult("review_candidate", "fixture", operational_use_allowed=True)


def test_ledger_origin_simulation_abstains_even_if_study_metadata_says_observed():
    pairs, evidence = fixture()
    pairs.attrs["data_origin"] = "simulation"
    assert evaluate_paired_study(pairs, evidence).status == "abstain"
