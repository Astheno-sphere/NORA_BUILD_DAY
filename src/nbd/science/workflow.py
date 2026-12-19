"""Bind legacy method-demo outputs to inspectable scientific packets.

A packet hashes locally available code, provenance metadata and output bytes.
It does not claim original input bytes were captured, nor grant field approval.
"""
from __future__ import annotations

import inspect
import platform
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from . import (
    Artifact, Evidence, ExperimentManifest, ExperimentResult, Metric,
    canonical_json, parse_json, sha256_file, sha256_json, verify_experiment,
)
from .archive import EvidenceArchive

REQUIRED_CHECKS = ("raw_input_replay", "independent_domain_validation", "metric_unit_review")
PACKET = "science.json"
INPUT_METADATA = "provenance.json"


def effective_parameters(fn, supplied: dict[str, Any] | None) -> dict[str, Any]:
    bound = inspect.signature(fn).bind(**(supplied or {}))
    bound.apply_defaults()
    result = dict(bound.arguments)
    canonical_json(result)  # fail before execution, rather than publishing NaN or opaque parameters
    return result


def source_digest() -> str:
    package = Path(__file__).resolve().parents[1]
    files = sorted(package.rglob("*.py"))
    files += sorted((package / "data").glob("*.json"))
    files += sorted((package / "data").glob("*.yaml"))
    files += sorted((package.parents[1] / "problems").glob("*.yaml"))
    return sha256_json({str(p.relative_to(package.parents[1])): sha256_file(p) for p in files})


def _environment() -> dict[str, str]:
    env = {"python": platform.python_version(), "platform": platform.system(),
           "machine": platform.machine()}
    for package in ("nbd", "numpy", "pandas", "scipy", "scikit-learn", "ortools", "mcp", "pandera", "pyarrow"):
        try:
            env[package] = version(package)
        except PackageNotFoundError:
            env[package] = "not-installed"
    return env


def build_packet(run_dir: Path, demo: str, params: dict, inputs: list,
                 rows: list[dict], filenames: list[str], summary: dict,
                 *, archive: EvidenceArchive | None = None) -> dict:
    metadata = {"data_inputs": inputs, "scope": "metadata_only_not_raw_inputs"}
    payload = canonical_json(metadata).encode("utf-8")
    (run_dir / INPUT_METADATA).write_bytes(payload)
    if archive is None:
        archive = EvidenceArchive(run_dir.parents[1] / "science" / "archive")
    archived = archive.put(payload, media_type="application/json",
                           source="provenance metadata")
    evidence = Evidence.from_bytes("input_metadata", INPUT_METADATA, "derived", payload, "1")
    seed = params.get("seed", 0)
    # For older functions without exposed seeds this field is a placeholder; the
    # source digest binds the internal defaults; full stochastic replay is unverified.
    manifest = ExperimentManifest(
        operation=f"nbd.solutions.{demo}", model_version="legacy-method-demo-v1",
        code_revision=source_digest(), seed=seed if type(seed) is int and 0 <= seed < 2**64 else 0,
        parameters=params, environment=_environment(), evidence=(evidence,),
    )
    media = {".json": "application/json", ".csv": "text/csv", ".html": "text/html"}
    artifacts = tuple(Artifact.capture(run_dir, name, media.get(Path(name).suffix, "application/octet-stream"))
                      for name in [*filenames, INPUT_METADATA])
    result = ExperimentResult(
        manifest.digest, tuple(Metric(r["key"], r["value"], r["unit"]) for r in rows),
        artifacts,
        warnings=("Raw input snapshots and independent domain validation are not bound to this legacy run.",
                  "Legacy units are inferred; source and output integrity is not physical validity."),
    )
    verification = verify_experiment(
        manifest, result, artifact_root=run_dir, evidence_payloads={"input_metadata": payload},
        required_checks=REQUIRED_CHECKS,
    )
    archive_info = {"digest": archived["digest"], "size_bytes": archived["size_bytes"],
                    "media_type": archived["media_type"], "storage": "content_addressed"}
    packet = {"manifest": manifest.to_dict(), "manifest_sha256": manifest.digest,
              "result": result.to_dict(), "result_sha256": result.digest,
              "verification": verification.to_dict(),
              "claim_scope": "method_demo_only", "operational_approved": False,
              "evidence_archive": archive_info,
              "workflow_summary_sha256": sha256_json(summary)}
    (run_dir / PACKET).write_text(canonical_json(packet), encoding="utf-8")
    return {"packet_sha256": sha256_file(run_dir / PACKET), "manifest_sha256": manifest.digest,
            "review_eligible": False, "blocked_checks": list(REQUIRED_CHECKS)}


def check_packet(run_dir: Path, expected_packet_hash: str, summary: dict) -> dict:
    """Recheck output bytes against stored hashes. Not a signature or hostile-disk security boundary."""
    try:
        packet_path = run_dir / PACKET
        if packet_path.is_symlink() or sha256_file(packet_path) != expected_packet_hash:
            raise ValueError("packet hash mismatch")
        packet = parse_json(packet_path.read_text(encoding="utf-8"))
        manifest = ExperimentManifest.from_dict(packet["manifest"])
        result = ExperimentResult.from_dict(packet["result"])
        if packet["manifest_sha256"] != manifest.digest or packet["result_sha256"] != result.digest:
            raise ValueError("manifest or result hash mismatch")
        metadata_path = run_dir / INPUT_METADATA
        if metadata_path.is_symlink():
            raise ValueError("metadata symlink")
        metadata_bytes = metadata_path.read_bytes()
        verification = verify_experiment(
            manifest, result, artifact_root=run_dir,
            evidence_payloads={"input_metadata": metadata_bytes}, required_checks=REQUIRED_CHECKS,
        )
        failures = [c.name for c in verification.checks if c.status == "fail"]
        if packet.get("workflow_summary_sha256") != sha256_json(summary):
            failures.append("workflow_summary_binding")
        archive_info = packet.get("evidence_archive")
        archive_digest = None
        if archive_info is not None:
            declared = next((item for item in manifest.evidence if item.name == "input_metadata"), None)
            expected_info = ({"digest": declared.content_sha256 if declared else None,
                              "size_bytes": len(metadata_bytes), "media_type": "application/json",
                              "storage": "content_addressed"})
            if archive_info != expected_info or archive_info.get("digest") is None:
                failures.append("evidence_archive_binding")
            else:
                archive_digest = archive_info["digest"]
                archive_root = run_dir.parents[1] / "science" / "archive"
                if not EvidenceArchive(archive_root).verify(archive_digest):
                    failures.append("evidence_archive_blob")
        return {"integrity_passed": not failures, "failed_checks": failures,
                "review_eligible": False, "operational_approved": False,
                "verification": verification.to_dict(),
                "metrics": [m.to_dict() for m in result.metrics],
                "parameters": manifest.parameters, "operation": manifest.operation,
                "manifest_sha256": manifest.digest, "evidence_digest": archive_digest}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {"integrity_passed": False, "failed_checks": [type(exc).__name__],
                "review_eligible": False, "operational_approved": False}
