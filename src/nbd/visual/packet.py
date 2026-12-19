"""Bind visual scene outputs to the shared NORA science kernel.

The packet records the scene as content-addressed evidence, hashes every
exchange artifact, archives the scene bytes and evaluates a conservative
evidence-tier claim. It never grants review eligibility or operational approval.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..science import (
    Artifact, Evidence, ExperimentManifest, ExperimentResult, Metric, canonical_json,
    parse_json, sha256_file, verify_experiment,
)
from ..science.archive import Claim, EvidenceArchive, EvidenceTier, assess_claim
from ..science.workflow import _environment, source_digest
from .scene import Scene

VISUAL_MANIFEST_SCHEMA = "nbd.visual.manifest.v1"
VISUAL_MODEL_VERSION = "visual-engine-v1"
VISUAL_REQUIRED_CHECKS = ("scene_replay", "independent_visual_review", "metric_unit_review")
ARTIFACT_FILES = {
    "scene": ("scene.json", "application/json"),
    "plate": ("plate.svg", "image/svg+xml"),
    "gltf": ("scene.gltf", "model/gltf+json"),
    "geojson": ("scene.geojson", "application/geo+json"),
}
ARTIFACT_NAMES = frozenset(name for name, _ in ARTIFACT_FILES.values())


def _claimed_tier(kind: str) -> EvidenceTier:
    if kind == "observed":
        return EvidenceTier.E3
    if kind in ("derived", "reference"):
        return EvidenceTier.E2
    if kind == "synthetic":
        return EvidenceTier.E1
    return EvidenceTier.E0


def _scene_metrics(scene: Scene) -> tuple[Metric, ...]:
    metrics = list(scene.metrics)
    existing = {metric.name for metric in metrics}
    for name, value, unit in (
        ("visual_layers", len(scene.layers), "layers"),
        ("visual_features", scene.feature_count(), "features"),
    ):
        if name not in existing:
            metrics.append(Metric(name, value, unit))
    return tuple(metrics)


def build_visual_packet(scene: Scene, scene_dir: str | Path,
                        archive: EvidenceArchive | None = None) -> dict[str, Any]:
    """Build the visual manifest after scene.json and exchange files exist."""
    directory = Path(scene_dir)
    scene_bytes = (directory / "scene.json").read_bytes()
    if sha256_file(directory / "scene.json") != scene.digest:
        raise ValueError("scene.json does not match the validated scene digest")
    if archive is None:
        archive = EvidenceArchive(directory.parent.parent / "science" / "archive")
    entry = archive.put(scene_bytes, media_type="application/json",
                        source=f"visual scene {scene.scene_id}")
    evidence = Evidence.from_bytes(
        "scene", f"visual.scene:{scene.scene_id}", scene.source.evidence_kind,
        scene_bytes, "1",
    )
    manifest = ExperimentManifest(
        operation="nbd.visual.render", model_version=VISUAL_MODEL_VERSION,
        code_revision=source_digest(), seed=0,
        parameters={
            "scene_id": scene.scene_id, "bbox": list(scene.bbox),
            "layer_ids": [layer.id for layer in scene.layers],
            "palette": "oxblood-gold-charcoal-paper",
            "renderer": "svg-v1", "exchange": ["geojson", "gltf"],
        },
        environment=_environment(), evidence=(evidence,),
    )
    metrics = _scene_metrics(scene)
    artifacts = tuple(
        Artifact.capture(directory, filename, media_type)
        for filename, media_type in ARTIFACT_FILES.values()
    )
    result = ExperimentResult(
        manifest.digest, metrics, artifacts,
        warnings=(
            "Visual output is a scenario estimate bound to declared geometry.",
            "Independent visual review and metric-unit review are not done.",
        ),
    )
    claim = Claim(
        claim_id=f"{scene.scene_id}.geometry",
        statement=(
            f"Rendered scene {scene.scene_id} reproduces the declared geometry, labels and "
            f"provenance for claim scope {scene.claim_scope}."
        ),
        tier=_claimed_tier(scene.source.evidence_kind), evidence=("scene",),
        assumptions=scene.assumptions or ("No assumptions declared in the scene.",),
        limitations=scene.limitations or ("Not field validation and not operational approval.",),
        uncertainty="Deterministic rendering; no statistical uncertainty model is applied to geometry.",
        metric=metrics[0].name if metrics else "",
    )
    assessment = assess_claim(claim, manifest)
    verification = verify_experiment(
        manifest, result, artifact_root=directory, evidence_payloads={"scene": scene_bytes},
        required_checks=VISUAL_REQUIRED_CHECKS,
    )
    archive_info = {
        "digest": entry["digest"], "size_bytes": entry["size_bytes"],
        "media_type": entry["media_type"], "storage": "content_addressed",
    }
    return {
        "schema": VISUAL_MANIFEST_SCHEMA,
        "scene_id": scene.scene_id, "title": scene.title,
        "scene_sha256": scene.digest,
        "manifest": manifest.to_dict(), "manifest_sha256": manifest.digest,
        "result": result.to_dict(), "result_sha256": result.digest,
        "verification": verification.to_dict(),
        "claim": claim.to_dict(), "claim_assessment": assessment,
        "archive": archive_info,
        "artifacts": {
            key: artifact.to_dict()
            for key, artifact in zip(ARTIFACT_FILES, artifacts)
        },
        "claim_scope": scene.claim_scope,
        "evidence_tier": claim.tier.name,
        "evidence_kind": scene.source.evidence_kind,
        "operational_approved": False,
        "review_eligible": False,
        "blocked_checks": list(VISUAL_REQUIRED_CHECKS),
        "boundary": (
            "Visual output is a scenario estimate from declared geometry. "
            "Not field evidence and not operational approval."
        ),
    }


def verify_visual_packet(scene_dir: str | Path) -> dict[str, Any]:
    """Recheck scene bytes, source archives, artifacts and the kernel binding."""
    directory = Path(scene_dir)
    try:
        manifest_path = directory / "visual_manifest.json"
        if manifest_path.is_symlink() or not manifest_path.is_file():
            raise ValueError("visual manifest is missing")
        packet = parse_json(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(packet, dict) or packet.get("schema") != VISUAL_MANIFEST_SCHEMA:
            raise ValueError("visual manifest is malformed")
        scene_path = directory / "scene.json"
        if scene_path.is_symlink() or not scene_path.is_file():
            raise ValueError("scene.json is missing")
        scene_bytes = scene_path.read_bytes()
        scene = Scene.from_dict(parse_json(scene_bytes))
        scene_sha = sha256_file(scene_path)
        failures: list[str] = []
        if scene.digest != scene_sha or packet.get("scene_sha256") != scene_sha:
            failures.append("scene_digest")
        if packet.get("scene_id") != scene.scene_id:
            failures.append("scene_binding")

        manifest = ExperimentManifest.from_dict(packet["manifest"])
        result = ExperimentResult.from_dict(packet["result"])
        claim = Claim.from_dict(packet["claim"])
        if packet.get("manifest_sha256") != manifest.digest:
            failures.append("manifest_sha256")
        if packet.get("result_sha256") != result.digest:
            failures.append("result_sha256")
        if manifest.operation != "nbd.visual.render":
            failures.append("operation_binding")
        if packet.get("operational_approved") is not False:
            failures.append("operational_approval")
        if packet.get("review_eligible") is not False:
            failures.append("review_eligibility")

        verification = verify_experiment(
            manifest, result, artifact_root=directory,
            evidence_payloads={"scene": scene_bytes}, required_checks=VISUAL_REQUIRED_CHECKS,
        )
        failures.extend(check.name for check in verification.checks if check.status == "fail")
        recomputed_claim = assess_claim(claim, manifest)
        if (packet.get("claim_assessment") != recomputed_claim
                or recomputed_claim.get("status") != "supported"):
            failures.append("claim_assessment")
        if packet.get("evidence_tier") != claim.tier.name:
            failures.append("evidence_tier")

        archive_info = packet.get("archive")
        declared = next((item for item in manifest.evidence if item.name == "scene"), None)
        expected_archive = {
            "digest": declared.content_sha256 if declared else None,
            "size_bytes": len(scene_bytes), "media_type": "application/json",
            "storage": "content_addressed",
        }
        if archive_info != expected_archive or expected_archive["digest"] is None:
            failures.append("evidence_archive_binding")
        else:
            archive = EvidenceArchive(directory.parent.parent / "science" / "archive")
            if not archive.verify(expected_archive["digest"]):
                failures.append("evidence_archive_blob")

        artifact_map = packet.get("artifacts")
        expected_keys = set(ARTIFACT_FILES)
        if not isinstance(artifact_map, dict) or set(artifact_map) != expected_keys:
            failures.append("artifact_map")
        else:
            for key, (filename, media_type) in ARTIFACT_FILES.items():
                expected = Artifact.capture(directory, filename, media_type).to_dict()
                if artifact_map.get(key) != expected:
                    failures.append(f"artifact_map:{key}")

        return {
            "integrity_passed": not failures, "failed_checks": failures,
            "scene_id": scene.scene_id, "scene_sha256": scene_sha,
            "manifest_sha256": manifest.digest, "result_sha256": result.digest,
            "evidence_tier": claim.tier.name, "evidence_kind": scene.source.evidence_kind,
            "claim_scope": scene.claim_scope, "claim_assessment": recomputed_claim,
            "verification": verification.to_dict(),
            "review_eligible": False, "operational_approved": False,
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {
            "integrity_passed": False, "failed_checks": [type(exc).__name__],
            "review_eligible": False, "operational_approved": False,
        }
