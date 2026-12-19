"""Reference and adversarial tests for the content-addressed science contract."""
from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path

import pytest

from nbd.science import (
    Artifact, Check, Evidence, ExperimentManifest, ExperimentResult, Metric,
    canonical_json, sha256_file, sha256_json, verify_experiment,
)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"),
                                    {1: "coerced key"}, {"x": (1, 2)},
                                    {"x": float("nan")}, b"bytes", "\ud800"])
def test_canonical_json_rejects_ambiguous_values(value):
    with pytest.raises((ValueError, TypeError)):
        canonical_json(value)


def test_canonical_json_golden_vector():
    value = {"z": [None, True, False, 2.5], "a": {"å": 2}}
    expected = '{"a":{"å":2},"z":[null,true,false,2.5]}'
    assert canonical_json(value) == expected
    assert sha256_json(value) == hashlib.sha256(expected.encode("utf-8")).hexdigest()
    assert sha256_json({"a": value["a"], "z": value["z"]}) == sha256_json(value)
    assert sha256_json(1) != sha256_json(1.0)
    assert sha256_json([1, 2]) != sha256_json([2, 1])
    value["cycle"] = value
    with pytest.raises(ValueError, match="cyclic"):
        canonical_json(value)


def make_manifest(parameters=None, evidence=()):
    return ExperimentManifest(operation="reference.mass_balance", model_version="1.0",
                              code_revision="a" * 40, seed=17,
                              parameters={} if parameters is None else parameters,
                              environment={"python": "3.12.0", "solver": "reference-v1"},
                              evidence=evidence)


def test_manifest_is_immutable_and_identity_covers_inputs():
    payload = b"raw data"
    evidence = Evidence.from_bytes("observations", "fixture", "synthetic", payload, "v1")
    params = {"limits": [5, 10], "units": "kg"}
    manifest = make_manifest(params, (evidence,))
    original = manifest.digest
    assert original == make_manifest({"units": "kg", "limits": [5, 10]}, (evidence,)).digest
    params["limits"].append(15)
    manifest.parameters["limits"].append(20)
    manifest.environment["solver"] = "changed"
    assert manifest.digest == original
    assert manifest.parameters == {"limits": [5, 10], "units": "kg"}
    assert make_manifest(params, (evidence,)).digest != original
    assert make_manifest({}, (evidence,)).digest != original
    with pytest.raises(FrozenInstanceError):
        manifest.seed = 18
    with pytest.raises(ValueError, match="duplicate evidence"):
        make_manifest({}, (evidence, evidence))


def test_strict_revision_seed_and_metric_values():
    with pytest.raises(ValueError, match="code_revision"):
        ExperimentManifest(operation="test", model_version="v1", code_revision="main",
                           seed=0, parameters={}, environment={"python": "3.11"})
    with pytest.raises(ValueError, match="seed"):
        ExperimentManifest(operation="test", model_version="v1", code_revision="a" * 40,
                           seed=True, parameters={}, environment={"python": "3.11"})
    with pytest.raises(ValueError, match="finite"):
        Metric("loss", float("inf"), "kg")
    with pytest.raises(TypeError, match="number"):
        Metric("loss", True, "kg")
    with pytest.raises(ValueError, match="unit"):
        Metric("loss", 1, "")
    with pytest.raises(ValueError, match="match"):
        Metric("loss", 1, "kg").difference(Metric("loss", 1, "g"))
    assert Metric("loss", 5, "kg").difference(Metric("loss", 3, "kg")) == Metric("loss", 2, "kg")


@pytest.fixture
def packet(tmp_path):
    raw = {"mass_in": 10, "mass_out": 10}
    evidence = Evidence.from_json("ledger", "analytic fixture", "synthetic", raw, "v1")
    manifest = make_manifest({"mass_unit": "kg"}, (evidence,))
    output = tmp_path / "result.json"
    output.write_text(canonical_json(raw), encoding="utf-8")
    artifact = Artifact.capture(tmp_path, "result.json", "application/json")
    assert artifact.content_sha256 == sha256_file(output)
    result = ExperimentResult(manifest.digest, (Metric("mass_residual", 0, "kg"),), (artifact,))
    # Independent computation from the numerical inputs in the fixture, rather
    # than treating the candidate's metric or status as verification evidence.
    residual = raw["mass_in"] - raw["mass_out"]
    checks = [Check("mass_balance", "pass" if residual == 0 else "fail",
                    "independently computed analytical residual", "reference checker")]
    return manifest, result, {"ledger": canonical_json(raw).encode("utf-8")}, checks


def test_packet_passes_integrity_review_gate(tmp_path, packet):
    manifest, result, payloads, checks = packet
    report = verify_experiment(manifest, result, artifact_root=tmp_path,
                               evidence_payloads=payloads, independent_checks=checks,
                               required_checks=("mass_balance",))
    assert report.eligible_for_review
    assert report.quality_score == 100
    assert report.result_sha256 == result.digest
    assert report.manifest_sha256 == manifest.digest
    assert json.loads(canonical_json(report.to_dict()))["eligible_for_review"] is True
    assert "approved" not in report.to_dict()


def test_absent_evidence_or_independent_report_blocks_review(tmp_path, packet):
    manifest, result, payloads, checks = packet
    report = verify_experiment(manifest, result, artifact_root=tmp_path)
    assert not report.eligible_for_review
    assert {c.name for c in report.checks if c.status == "unknown"} >= {
        "evidence:ledger", "independent_checks_declared"}
    report = verify_experiment(manifest, result, artifact_root=tmp_path,
                               evidence_payloads=payloads, independent_checks=checks,
                               required_checks=("not_performed",))
    assert not report.eligible_for_review
    assert any(c.name == "independent:not_performed" and c.status == "unknown" for c in report.checks)
    assert report.quality_score < 100


def test_integrity_check_rejects_changed_evidence_artifact_and_manifest(tmp_path, packet):
    manifest, result, payloads, checks = packet
    (tmp_path / "result.json").write_text("tampered", encoding="utf-8")
    other_manifest = make_manifest({"mass_unit": "g"}, manifest.evidence)
    report = verify_experiment(other_manifest, result, artifact_root=tmp_path,
                               evidence_payloads={"ledger": b"tampered"},
                               independent_checks=checks, required_checks=("mass_balance",))
    assert not report.eligible_for_review
    assert {c.name for c in report.checks if c.status == "fail"} >= {
        "manifest_binding", "evidence:ledger", "artifact:result.json"}


def test_required_checks_cannot_be_downgraded_and_optional_penalties_count(tmp_path, packet):
    manifest, result, payloads, checks = packet
    failed = Check("mass_balance", "fail", "residual exceeded tolerance", "external", required=False)
    optional = Check("performance", "fail", "runtime budget exceeded", "timer", required=False)
    report = verify_experiment(manifest, result, artifact_root=tmp_path, evidence_payloads=payloads,
                               independent_checks=(failed, optional), required_checks=("mass_balance",))
    assert not report.eligible_for_review
    assert report.quality_score < 100
    assert any(c.name == "independent:mass_balance" and c.required for c in report.checks)
    report = verify_experiment(manifest, result, artifact_root=tmp_path, evidence_payloads=payloads,
                               independent_checks=(*checks, optional), required_checks=("mass_balance",))
    assert report.eligible_for_review
    assert report.quality_score < 100


@pytest.mark.parametrize("relative", ["../outside.bin", "/etc/passwd", "C:/secret", "out\\x",
                                      "a//b", "./b", ".", "a/../b", "a\x00b"])
def test_artifact_paths_fail_closed(relative):
    with pytest.raises(ValueError, match="artifact path"):
        Artifact(relative, "b" * 64, 0)


def test_symlink_and_dangling_artifacts_fail_closed(tmp_path, packet):
    manifest, result, payloads, checks = packet
    target = tmp_path / "result.json"
    other = tmp_path / "other.json"
    other.write_bytes(target.read_bytes())
    target.unlink()
    target.symlink_to(other)
    with pytest.raises(ValueError, match="symlink"):
        Artifact.capture(tmp_path, "result.json")
    report = verify_experiment(manifest, result, artifact_root=tmp_path, evidence_payloads=payloads,
                               independent_checks=checks, required_checks=("mass_balance",))
    assert not report.eligible_for_review
    other.unlink()
    assert not verify_experiment(manifest, result, artifact_root=tmp_path, evidence_payloads=payloads,
                                 independent_checks=checks, required_checks=("mass_balance",)).eligible_for_review


def test_failed_or_empty_candidate_cannot_pass(tmp_path):
    manifest = make_manifest()
    result = ExperimentResult(manifest.digest, status="failed")
    report = verify_experiment(manifest, result, artifact_root=tmp_path,
                               independent_checks=(Check("fake", "pass", "not sufficient", "fixture"),),
                               required_checks=("fake",))
    assert not report.eligible_for_review
    assert any(c.name == "candidate_status" and c.status == "fail" for c in report.checks)


def test_persisted_packet_roundtrip_and_strict_decode(tmp_path, packet):
    from nbd.science import VerificationReport, parse_json

    manifest, result, payloads, checks = packet
    restored_m = ExperimentManifest.from_dict(parse_json(canonical_json(manifest.to_dict())))
    restored_r = ExperimentResult.from_dict(parse_json(canonical_json(result.to_dict())))
    assert restored_m.digest == manifest.digest
    assert restored_r.digest == result.digest
    report = verify_experiment(restored_m, restored_r, artifact_root=tmp_path,
                               evidence_payloads=payloads, independent_checks=checks,
                               required_checks=("mass_balance",))
    data = parse_json(canonical_json(report.to_dict()))
    assert VerificationReport.from_dict(data) == report
    data["eligible_for_review"] = False
    with pytest.raises(ValueError, match="inconsistent"):
        VerificationReport.from_dict(data)
    with pytest.raises(ValueError, match="duplicate JSON key"):
        parse_json('{"a":1,"a":2}')
    with pytest.raises(ValueError, match="non-finite"):
        parse_json('{"a":NaN}')
    with pytest.raises(ValueError, match="unsupported experiment schema"):
        ExperimentManifest.from_dict({**manifest.to_dict(), "schema": "different"})
    with pytest.raises(ValueError, match="expected exactly"):
        ExperimentResult.from_dict({**result.to_dict(), "untracked": "value"})


def test_unregistered_evidence_cannot_be_silently_ignored(tmp_path, packet):
    manifest, result, payloads, checks = packet
    report = verify_experiment(manifest, result, artifact_root=tmp_path,
                               evidence_payloads={**payloads, "undeclared": b"bytes"},
                               independent_checks=checks, required_checks=("mass_balance",))
    assert not report.eligible_for_review
    assert any(c.name == "unregistered_evidence" and c.status == "fail" for c in report.checks)
