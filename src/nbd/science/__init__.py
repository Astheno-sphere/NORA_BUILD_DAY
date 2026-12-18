"""Scientific run contracts and conservative quality gates for NORA.

These are dependency-free building blocks, not a claim of domain validity.
A passing gate makes a candidate eligible for human/domain review, not deployment.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
from typing import Any, Iterable, Mapping

SCHEMA = "nbd.science.v1"
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_REVISION = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_EVIDENCE_KINDS = frozenset({"observed", "synthetic", "assumed", "derived", "reference"})


def _validate_json(value: Any, active: set[int]) -> None:
    """Do not silently coerce Python types, non-finite values, or dictionary keys."""
    kind = type(value)
    if value is None or kind in (bool, int):
        return
    if kind is float:
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return
    if kind is str:
        value.encode("utf-8", errors="strict")
        return
    if kind not in (list, dict):
        raise TypeError(f"not a JSON value: {kind.__name__}")
    marker = id(value)
    if marker in active:
        raise ValueError("cyclic JSON value")
    active.add(marker)
    try:
        if kind is dict:
            for key, item in value.items():
                if type(key) is not str:
                    raise TypeError("JSON object keys must be strings")
                _validate_json(key, active)
                _validate_json(item, active)
        else:
            for item in value:
                _validate_json(item, active)
    finally:
        active.remove(marker)


def canonical_json(value: Any) -> str:
    """A versioned, deterministic Python JSON encoding (not RFC 8785/JCS).

    It preserves distinctions such as integral vs float literals, sorts object
    keys, preserves array order, emits UTF-8, and rejects NaN/Infinity and Python
    objects that would otherwise be silently converted. Pin this schema and the
    Python version for cross-runtime reproducibility.
    """
    _validate_json(value, set())
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def parse_json(payload: str | bytes) -> Any:
    """Read persisted JSON without accepting duplicate object keys or non-finite values."""
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key!r}")
            result[key] = value
        return result

    if type(payload) is bytes:
        payload = payload.decode("utf-8", errors="strict")
    if type(payload) is not str:
        raise TypeError("payload must be UTF-8 bytes or a string")
    value = json.loads(payload, object_pairs_hook=pairs)
    _validate_json(value, set())
    return value


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _file_digest_size(path: Path) -> tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            hasher.update(block)
            size += len(block)
    return hasher.hexdigest(), size


def sha256_file(path: str | Path) -> str:
    return _file_digest_size(Path(path))[0]


def _nonempty(value: str, field: str) -> None:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    value.encode("utf-8", errors="strict")


def _digest(value: str, field: str) -> None:
    if type(value) is not str or _SHA256.fullmatch(value) is None:
        raise ValueError(f"{field} must be a lowercase SHA-256 digest")


def _object_fields(data: Any, fields: str) -> dict[str, Any]:
    expected = set(fields.split())
    if type(data) is not dict or set(data) != expected:
        raise ValueError(f"expected exactly these JSON fields: {', '.join(sorted(expected))}")
    _validate_json(data, set())
    return data


def _records(data: Any, factory) -> tuple[Any, ...]:
    if type(data) is not list:
        raise ValueError("expected a JSON array")
    return tuple(factory(item) for item in data)


def _unique(names: Iterable[str], field: str) -> None:
    values = tuple(names)
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {field}")


@dataclass(frozen=True)
class Evidence:
    """Content identity and provenance; classification is not authentication."""

    name: str
    source: str
    kind: str
    content_sha256: str
    version: str

    def __post_init__(self) -> None:
        for label in ("name", "source", "version"):
            _nonempty(getattr(self, label), label)
        if self.kind not in _EVIDENCE_KINDS:
            raise ValueError(f"invalid evidence kind: {self.kind!r}")
        _digest(self.content_sha256, "content_sha256")

    @classmethod
    def from_bytes(cls, name: str, source: str, kind: str, payload: bytes,
                   version: str) -> Evidence:
        if type(payload) is not bytes:
            raise TypeError("payload must be immutable bytes")
        return cls(name, source, kind, hashlib.sha256(payload).hexdigest(), version)

    @classmethod
    def from_json(cls, name: str, source: str, kind: str, payload: Any,
                  version: str) -> Evidence:
        return cls(name, source, kind, sha256_json(payload), version)

    @classmethod
    def from_dict(cls, data: Any) -> Evidence:
        return cls(**_object_fields(data, "name source kind content_sha256 version"))

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "source": self.source, "kind": self.kind,
                "content_sha256": self.content_sha256, "version": self.version}


@dataclass(frozen=True, init=False)
class ExperimentManifest:
    """Immutable inputs to one reproducible, schema-versioned scientific run.

    Parameters are stored as canonical JSON and returned as fresh objects, so
    mutating a caller's dictionaries after construction cannot change identity.
    """

    operation: str
    model_version: str
    code_revision: str
    seed: int
    evidence: tuple[Evidence, ...]
    _parameters_json: str
    _environment_json: str

    def __init__(self, *, operation: str, model_version: str, code_revision: str,
                 seed: int, parameters: dict[str, Any], environment: dict[str, str],
                 evidence: Iterable[Evidence] = ()) -> None:
        _nonempty(operation, "operation")
        _nonempty(model_version, "model_version")
        if type(code_revision) is not str or _REVISION.fullmatch(code_revision) is None:
            raise ValueError("code_revision must be a full 40- or 64-digit lowercase digest")
        if type(seed) is not int or not 0 <= seed < 2 ** 64:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(parameters) is not dict or type(environment) is not dict or not environment:
            raise ValueError("parameters and non-empty environment must be JSON objects")
        for key, version in environment.items():
            _nonempty(key, "environment key")
            _nonempty(version, "environment version")
        records = tuple(evidence)
        if any(not isinstance(item, Evidence) for item in records):
            raise TypeError("evidence must contain Evidence records")
        _unique((item.name for item in records), "evidence names")
        object.__setattr__(self, "operation", operation)
        object.__setattr__(self, "model_version", model_version)
        object.__setattr__(self, "code_revision", code_revision)
        object.__setattr__(self, "seed", seed)
        object.__setattr__(self, "evidence", tuple(sorted(records, key=lambda item: item.name)))
        object.__setattr__(self, "_parameters_json", canonical_json(parameters))
        object.__setattr__(self, "_environment_json", canonical_json(environment))

    @classmethod
    def from_dict(cls, data: Any) -> ExperimentManifest:
        data = _object_fields(data, "schema operation model_version code_revision seed parameters environment evidence")
        if data["schema"] != SCHEMA:
            raise ValueError("unsupported experiment schema")
        return cls(operation=data["operation"], model_version=data["model_version"],
                   code_revision=data["code_revision"], seed=data["seed"], parameters=data["parameters"],
                   environment=data["environment"], evidence=_records(data["evidence"], Evidence.from_dict))

    @property
    def parameters(self) -> dict[str, Any]:
        return json.loads(self._parameters_json)

    @property
    def environment(self) -> dict[str, str]:
        return json.loads(self._environment_json)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "operation": self.operation,
                "model_version": self.model_version, "code_revision": self.code_revision,
                "seed": self.seed, "parameters": self.parameters,
                "environment": self.environment,
                "evidence": [item.to_dict() for item in self.evidence]}

    @property
    def digest(self) -> str:
        return sha256_json(self.to_dict())


@dataclass(frozen=True)
class Metric:
    """A finite scalar with an explicit unit (use '1' for dimensionless)."""

    name: str
    value: int | float
    unit: str

    def __post_init__(self) -> None:
        _nonempty(self.name, "metric name")
        _nonempty(self.unit, "metric unit")
        if type(self.value) not in (int, float):
            raise TypeError("metric value must be a real JSON number")
        if type(self.value) is float and not math.isfinite(self.value):
            raise ValueError("metric value must be finite")

    @classmethod
    def from_dict(cls, data: Any) -> Metric:
        return cls(**_object_fields(data, "name value unit"))

    def difference(self, other: Metric) -> Metric:
        """No implicit unit conversion or comparison across different measures."""
        if self.name != other.name or self.unit != other.unit:
            raise ValueError("metric names and units must match before comparison")
        return Metric(self.name, self.value - other.value, self.unit)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "value": self.value, "unit": self.unit}


def _relative_path(value: str) -> PurePosixPath:
    _nonempty(value, "artifact path")
    path = PurePosixPath(value)
    if (path.is_absolute() or not path.parts or path.as_posix() != value
            or ".." in path.parts or "\\" in value or ":" in value or "\x00" in value):
        raise ValueError("artifact path must be a normalized POSIX-relative path")
    return path


def _artifact_file(root: str | Path, relative: str) -> Path:
    path = Path(root).resolve(strict=True)
    if not path.is_dir():
        raise ValueError("artifact root must be a directory")
    for component in _relative_path(relative).parts:
        path /= component
        if path.is_symlink():
            raise ValueError("symlinks are not allowed in artifact paths")
    if not path.is_file():
        raise ValueError("artifact must be a regular file")
    return path


@dataclass(frozen=True)
class Artifact:
    path: str
    content_sha256: str
    size_bytes: int
    media_type: str = "application/octet-stream"

    def __post_init__(self) -> None:
        _relative_path(self.path)
        _digest(self.content_sha256, "content_sha256")
        _nonempty(self.media_type, "media_type")
        if type(self.size_bytes) is not int or self.size_bytes < 0:
            raise ValueError("size_bytes must be a non-negative integer")

    @classmethod
    def capture(cls, root: str | Path, path: str,
                media_type: str = "application/octet-stream") -> Artifact:
        digest, size = _file_digest_size(_artifact_file(root, path))
        return cls(path, digest, size, media_type)

    @classmethod
    def from_dict(cls, data: Any) -> Artifact:
        return cls(**_object_fields(data, "path content_sha256 size_bytes media_type"))

    def matches(self, root: str | Path) -> bool:
        digest, size = _file_digest_size(_artifact_file(root, self.path))
        return digest == self.content_sha256 and size == self.size_bytes

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "content_sha256": self.content_sha256,
                "size_bytes": self.size_bytes, "media_type": self.media_type}


@dataclass(frozen=True)
class ExperimentResult:
    manifest_sha256: str
    metrics: tuple[Metric, ...] = ()
    artifacts: tuple[Artifact, ...] = ()
    status: str = "candidate"
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _digest(self.manifest_sha256, "manifest_sha256")
        if self.status not in ("candidate", "failed"):
            raise ValueError("result status must be candidate or failed")
        metrics, artifacts = tuple(self.metrics), tuple(self.artifacts)
        warnings = tuple(self.warnings)
        if any(not isinstance(m, Metric) for m in metrics):
            raise TypeError("metrics must contain Metric records")
        if any(not isinstance(a, Artifact) for a in artifacts):
            raise TypeError("artifacts must contain Artifact records")
        if isinstance(self.warnings, str):
            raise TypeError("warnings must be an iterable of strings, not a string")
        for warning in warnings:
            _nonempty(warning, "warning")
        _unique((m.name for m in metrics), "metric names")
        _unique((a.path for a in artifacts), "artifact paths")
        object.__setattr__(self, "metrics", tuple(sorted(metrics, key=lambda m: m.name)))
        object.__setattr__(self, "artifacts", tuple(sorted(artifacts, key=lambda a: a.path)))
        object.__setattr__(self, "warnings", warnings)

    @classmethod
    def from_dict(cls, data: Any) -> ExperimentResult:
        data = _object_fields(data, "schema manifest_sha256 status metrics artifacts warnings")
        if data["schema"] != SCHEMA or type(data["warnings"]) is not list:
            raise ValueError("unsupported result schema or malformed warnings")
        return cls(data["manifest_sha256"], _records(data["metrics"], Metric.from_dict),
                   _records(data["artifacts"], Artifact.from_dict), data["status"], tuple(data["warnings"]))

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "manifest_sha256": self.manifest_sha256,
                "status": self.status, "metrics": [m.to_dict() for m in self.metrics],
                "artifacts": [a.to_dict() for a in self.artifacts],
                "warnings": list(self.warnings)}

    @property
    def digest(self) -> str:
        return sha256_json(self.to_dict())


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str
    source: str
    required: bool = True

    def __post_init__(self) -> None:
        for label in ("name", "detail", "source"):
            _nonempty(getattr(self, label), label)
        if self.status not in ("pass", "fail", "unknown"):
            raise ValueError("check status must be pass, fail or unknown")
        if type(self.required) is not bool:
            raise TypeError("required must be boolean")

    @classmethod
    def from_dict(cls, data: Any) -> Check:
        return cls(**_object_fields(data, "name status detail source required"))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status, "detail": self.detail,
                "source": self.source, "required": self.required}


@dataclass(frozen=True)
class VerificationReport:
    manifest_sha256: str
    result_sha256: str
    checks: tuple[Check, ...]

    def __post_init__(self) -> None:
        _digest(self.manifest_sha256, "manifest_sha256")
        _digest(self.result_sha256, "result_sha256")
        checks = tuple(self.checks)
        if not checks or any(not isinstance(check, Check) for check in checks):
            raise ValueError("verification requires Check records")
        _unique((check.name for check in checks), "check names")
        object.__setattr__(self, "checks", checks)

    @classmethod
    def from_dict(cls, data: Any) -> VerificationReport:
        data = _object_fields(data, "schema manifest_sha256 result_sha256 checks quality_score eligible_for_review")
        if data["schema"] != SCHEMA:
            raise ValueError("unsupported verification schema")
        report = cls(data["manifest_sha256"], data["result_sha256"], _records(data["checks"], Check.from_dict))
        if (type(data["eligible_for_review"]) is not bool
                or data["eligible_for_review"] != report.eligible_for_review
                or type(data["quality_score"]) not in (int, float)
                or data["quality_score"] != report.quality_score):
            raise ValueError("verification summary is inconsistent with checks")
        return report

    @property
    def eligible_for_review(self) -> bool:
        return any(c.required for c in self.checks) and all(
            c.status == "pass" for c in self.checks if c.required)

    @property
    def quality_score(self) -> float:
        """Fraction of passed checks, as a diagnostic, NOT scientific confidence."""
        return 100.0 * sum(c.status == "pass" for c in self.checks) / len(self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "manifest_sha256": self.manifest_sha256,
                "result_sha256": self.result_sha256,
                "quality_score": self.quality_score,
                "eligible_for_review": self.eligible_for_review,
                "checks": [check.to_dict() for check in self.checks]}


def verify_experiment(manifest: ExperimentManifest, result: ExperimentResult, *,
                      artifact_root: str | Path | None = None,
                      evidence_payloads: Mapping[str, bytes] | None = None,
                      independent_checks: Iterable[Check] = (),
                      required_checks: Iterable[str] = ()) -> VerificationReport:
    """Bind a candidate to its inputs, verify bytes, require external check reports.

    `required_checks` is set by the reviewer, not by the candidate. At least one
    independent domain check must be explicitly required. Missing evidence or
    checks fail closed. Passing reports are eligible for REVIEW only; this code
    cannot authenticate the checker or establish a model's physical validity.
    Evidence payloads are the original bytes (canonical UTF-8 JSON for from_json).
    Artifact file checks assume a non-hostile workspace; this is not a sandbox.
    """
    payloads = evidence_payloads if evidence_payloads is not None else {}
    checks: list[Check] = []

    def record(name: str, status: str, detail: str) -> None:
        checks.append(Check(name, status, detail, SCHEMA))

    record("manifest_binding", "pass" if result.manifest_sha256 == manifest.digest else "fail",
           "Result must bind to the exact manifest hash.")
    record("candidate_status", "pass" if result.status == "candidate" else "fail",
           "Failed runs cannot be promoted for review.")
    record("metrics_present", "pass" if result.metrics else "unknown",
           "A scientific candidate needs at least one finite, unit-labelled metric.")
    record("evidence_present", "pass" if manifest.evidence else "unknown",
           "At least one evidence record must be declared.")
    unregistered = set(payloads) - {item.name for item in manifest.evidence}
    if unregistered:
        record("unregistered_evidence", "fail", "Supplied evidence bytes are not registered in the manifest.")
    for item in manifest.evidence:
        supplied = payloads.get(item.name)
        if supplied is None:
            status = "unknown"
        elif type(supplied) is not bytes:
            status = "fail"
        else:
            status = "pass" if hashlib.sha256(supplied).hexdigest() == item.content_sha256 else "fail"
        record(f"evidence:{item.name}", status, "Original evidence bytes must match the declared digest.")
    record("artifacts_present", "pass" if result.artifacts else "unknown",
           "At least one inspectable output artifact must be declared.")
    for artifact in result.artifacts:
        if artifact_root is None:
            status = "unknown"
        else:
            try:
                status = "pass" if artifact.matches(artifact_root) else "fail"
            except (OSError, ValueError):
                status = "fail"
        record(f"artifact:{artifact.path}", status, "Output bytes and length must match the manifest.")

    external = tuple(independent_checks)
    if any(not isinstance(check, Check) for check in external):
        raise TypeError("independent_checks must contain Check records")
    _unique((check.name for check in external), "independent check names")
    if isinstance(required_checks, str):
        raise TypeError("required_checks must be an iterable of check names, not a string")
    expected = tuple(required_checks)
    for name in expected:
        _nonempty(name, "required check name")
    _unique(expected, "required check names")
    record("independent_checks_declared", "pass" if expected else "unknown",
           "Reviewer must specify at least one required domain check.")
    provided = {item.name: item for item in external}
    for name in sorted(set(provided) | set(expected)):
        item = provided.get(name)
        if item is None:
            checks.append(Check(f"independent:{name}", "unknown", "Required report missing.", SCHEMA))
        else:
            checks.append(Check(f"independent:{name}", item.status, item.detail,
                                item.source, item.required or name in expected))
    return VerificationReport(manifest.digest, result.digest, tuple(checks))
