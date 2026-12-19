"""Content-addressed evidence archive and evidence-tier claim checks.

The archive stores raw bytes under their SHA-256 digest, so an input can be
replayed by content identity. A claim binds a statement to declared evidence
records and cannot claim a tier above what those records support. Nothing here
authenticates a provider, validates a model or approves an operational decision.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import IntEnum
import hashlib
import mimetypes
import os
from pathlib import Path
import re
import threading
from typing import Any
from uuid import uuid4

from . import ExperimentManifest, canonical_json, parse_json

ARCHIVE_SCHEMA = "nbd.evidence_archive.v1"
CLAIM_SCHEMA = "nbd.science.claim.v1"
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_CLAIM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}


class ArchiveError(ValueError):
    """An archive blob is missing, corrupt or referenced with an invalid digest."""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _root_lock(root: Path) -> threading.Lock:
    key = str(root.resolve())
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _text(value: Any, field: str, maximum: int = 300) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{field} must be a non-empty string of at most {maximum} characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{field} may not contain control characters")
    return value.strip()


def _digest(value: Any, field: str = "digest") -> str:
    if type(value) is not str or _DIGEST.fullmatch(value) is None:
        raise ValueError(f"{field} must be a lowercase SHA-256 digest")
    return value


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


class EvidenceArchive:
    """File-backed content-addressed store under ``root/sha256/``.

    Writes are atomic per blob. An existing blob is re-hashed before reuse; any
    mismatch raises instead of overwriting. This is a local research store, not a
    write-once object store or a security boundary against a hostile host.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _blob_path(self, digest: str) -> Path:
        return self.root / "sha256" / digest[:2] / digest

    def _index_path(self) -> Path:
        return self.root / "index.json"

    def _read_index(self) -> dict[str, Any]:
        path = self._index_path()
        if not path.is_file():
            return {"schema": ARCHIVE_SCHEMA, "entries": {}}
        data = parse_json(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("schema") != ARCHIVE_SCHEMA
                or not isinstance(data.get("entries"), dict)):
            raise ArchiveError("archive index is malformed")
        for digest, entry in data["entries"].items():
            _digest(digest, "index digest")
            if (not isinstance(entry, dict) or entry.get("digest") != digest
                    or type(entry.get("size_bytes")) is not int or entry["size_bytes"] < 0
                    or not isinstance(entry.get("media_type"), str)
                    or not isinstance(entry.get("stored_at"), str)):
                raise ArchiveError("archive index entry is malformed")
        return data

    def _write_index(self, index: dict[str, Any]) -> None:
        path = self._index_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".index.{uuid4().hex}.tmp")
        temporary.write_text(canonical_json(index), encoding="utf-8")
        os.replace(temporary, path)

    def put(self, payload: bytes, *, media_type: str = "application/octet-stream",
            source: str = "") -> dict[str, Any]:
        if type(payload) is not bytes:
            raise TypeError("archive payload must be immutable bytes")
        media_type = _text(media_type, "media_type", 120)
        source = source.strip() if isinstance(source, str) else ""
        if len(source) > 300 or any(ord(c) < 32 or ord(c) == 127 for c in source):
            raise ValueError("source must be at most 300 characters without control characters")
        digest = _sha256(payload)
        path = self._blob_path(digest)
        with _root_lock(self.root):
            if path.exists():
                if not path.is_file() or _sha256(path.read_bytes()) != digest:
                    raise ArchiveError("existing archive blob does not match its digest")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_name(f".{digest}.{uuid4().hex}.tmp")
                temporary.write_bytes(payload)
                os.replace(temporary, path)
            index = self._read_index()
            previous = index["entries"].get(digest)
            entry = {
                "digest": digest,
                "size_bytes": len(payload),
                "media_type": previous["media_type"] if previous else media_type,
                "source": previous.get("source", source) if previous else source,
                "stored_at": previous["stored_at"] if previous else _utcnow(),
            }
            index["entries"][digest] = entry
            self._write_index(index)
        return dict(entry)

    def put_json(self, value: Any) -> dict[str, Any]:
        payload = canonical_json(value).encode("utf-8")
        return self.put(payload, media_type="application/json")

    def put_file(self, path: str | Path, *, media_type: str | None = None) -> dict[str, Any]:
        file_path = Path(path)
        if media_type is None:
            media_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        return self.put(file_path.read_bytes(), media_type=media_type)

    def get(self, digest: str) -> bytes:
        digest = _digest(digest)
        path = self._blob_path(digest)
        try:
            payload = path.read_bytes()
        except OSError:
            raise ArchiveError("archive blob is missing") from None
        if _sha256(payload) != digest:
            raise ArchiveError("archive blob does not match its digest")
        return payload

    def verify(self, digest: str) -> bool:
        try:
            self.get(digest)
            return True
        except ArchiveError:
            return False

    def entries(self) -> list[dict[str, Any]]:
        with _root_lock(self.root):
            index = self._read_index()
        return [dict(index["entries"][digest]) for digest in sorted(index["entries"])]


class EvidenceTier(IntEnum):
    """Evidence hierarchy. Higher tiers need stronger support, never self-claim."""

    E0 = 0
    E1 = 1
    E2 = 2
    E3 = 3
    E4 = 4
    E5 = 5

    @property
    def label(self) -> str:
        return f"{self.name} {_TIER_LABELS[self]}"

    @property
    def description(self) -> str:
        return _TIER_DESCRIPTIONS[self]


_TIER_LABELS = (
    "Unsupported claim",
    "Synthetic evidence",
    "Reproduced computation",
    "Calibrated model",
    "Observed and verified",
    "Independently validated",
)
_TIER_DESCRIPTIONS = (
    "Hypothesis or missing evidence.",
    "Method development and controlled scenarios.",
    "Repeatable mathematical output under declared assumptions.",
    "Estimated with real observations and tested on holdout data.",
    "Quality-controlled operational observations.",
    "Replicated against external evidence or an independent model.",
)

# Base cap of an evidence kind before independent validation is declared.
_KIND_CAP = {
    "assumed": EvidenceTier.E0,
    "synthetic": EvidenceTier.E1,
    "derived": EvidenceTier.E2,
    "reference": EvidenceTier.E2,
    "observed": EvidenceTier.E3,
}


@dataclass(frozen=True)
class Claim:
    """One scientific statement and the evidence that is allowed to support it."""

    claim_id: str
    statement: str
    tier: EvidenceTier
    evidence: tuple[str, ...]
    assumptions: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    uncertainty: str = ""
    metric: str = ""
    independent_validation: str = ""

    def __post_init__(self) -> None:
        if type(self.claim_id) is not str or _CLAIM_ID.fullmatch(self.claim_id) is None:
            raise ValueError("claim_id must match [A-Za-z0-9][A-Za-z0-9._-]{0,79}")
        statement = _text(self.statement, "statement", 1000)
        if not isinstance(self.tier, EvidenceTier):
            raise TypeError("tier must be an EvidenceTier")
        evidence = tuple(self.evidence)
        if not evidence or any(not isinstance(name, str) or not name.strip() for name in evidence):
            raise ValueError("evidence must name at least one declared evidence record")
        if len(set(evidence)) != len(evidence):
            raise ValueError("evidence names must be unique")
        assumptions = tuple(_text(item, "assumption", 300) for item in self.assumptions)
        limitations = tuple(_text(item, "limitation", 300) for item in self.limitations)
        uncertainty = "" if self.uncertainty == "" else _text(self.uncertainty, "uncertainty")
        metric = "" if self.metric == "" else _text(self.metric, "metric", 120)
        if self.independent_validation == "":
            validation = ""
        else:
            validation = _digest(self.independent_validation, "independent_validation")
        object.__setattr__(self, "statement", statement)
        object.__setattr__(self, "evidence", evidence)
        object.__setattr__(self, "assumptions", assumptions)
        object.__setattr__(self, "limitations", limitations)
        object.__setattr__(self, "uncertainty", uncertainty)
        object.__setattr__(self, "metric", metric)
        object.__setattr__(self, "independent_validation", validation)

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id, "statement": self.statement,
            "tier": self.tier.name, "evidence": list(self.evidence),
            "assumptions": list(self.assumptions), "limitations": list(self.limitations),
            "uncertainty": self.uncertainty, "metric": self.metric,
            "independent_validation": self.independent_validation,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Claim:
        fields = {"claim_id", "statement", "tier", "evidence", "assumptions",
                  "limitations", "uncertainty", "metric", "independent_validation"}
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError("claim object has unexpected fields")
        tier = data["tier"]
        if not isinstance(tier, str) or tier not in EvidenceTier.__members__:
            raise ValueError("claim tier must be E0..E5")
        return cls(data["claim_id"], data["statement"], EvidenceTier[tier],
                   tuple(data["evidence"]), tuple(data["assumptions"]),
                   tuple(data["limitations"]), data["uncertainty"], data["metric"],
                   data["independent_validation"])


def assess_claim(claim: Claim, manifest: ExperimentManifest) -> dict[str, Any]:
    """Compare a claimed evidence tier with what the declared evidence supports.

    Synthetic evidence caps at E1. Observed evidence caps at E3. E4 needs observed
    evidence plus a declared independent validation digest. E5 additionally needs
    observed evidence from at least two distinct sources. A digest is a pointer,
    not authentication of the review behind it.
    """
    if not isinstance(claim, Claim):
        raise TypeError("claim must be a Claim")
    if not isinstance(manifest, ExperimentManifest):
        raise TypeError("manifest must be an ExperimentManifest")
    by_name = {item.name: item for item in manifest.evidence}
    missing = sorted(set(claim.evidence) - set(by_name))
    supported = EvidenceTier.E0
    issues: list[str] = []
    observed_sources: set[str] = set()
    for name in claim.evidence:
        item = by_name.get(name)
        if item is None:
            continue
        supported = max(supported, _KIND_CAP[item.kind])
        if item.kind == "observed":
            observed_sources.add(item.source)
    if observed_sources and claim.independent_validation:
        supported = max(supported, EvidenceTier.E4)
        if len(observed_sources) >= 2:
            supported = max(supported, EvidenceTier.E5)
    if missing:
        issues.append("evidence not in manifest: " + ", ".join(missing))
    if claim.tier >= EvidenceTier.E4 and not observed_sources:
        issues.append("E4 and E5 require observed evidence")
    if claim.tier >= EvidenceTier.E4 and not claim.independent_validation:
        issues.append("E4 and E5 require an independent validation record digest")
    if claim.tier >= EvidenceTier.E5 and len(observed_sources) < 2:
        issues.append("E5 requires observed evidence from at least two distinct sources")
    if claim.tier > supported:
        issues.append(f"claimed {claim.tier.label} exceeds supported {supported.label}")
    return {
        "schema": CLAIM_SCHEMA, "claim_id": claim.claim_id,
        "claimed_tier": claim.tier.name, "supported_tier": supported.name,
        "status": "supported" if not issues else "not_supported",
        "issues": issues, "operational_approved": False,
    }
