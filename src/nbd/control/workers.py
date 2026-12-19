"""Worker and runtime manifests for plug-and-play execution planning.

A manifest declares where a tool family is meant to run, which licence and
network rules apply and how far it has been promoted. A manifest is a plan, not
proof that a runtime exists or that a tool is installed. Promotion is never
automatic: discovery, testing and approval are separate stages.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
import re
from typing import Any

import yaml

from ..capabilities.registry import REGISTRY as CAPABILITIES

ISOLATIONS = frozenset({"remote", "process", "container", "microvm"})
NETWORKS = frozenset({"none", "allowlist", "provider"})
_WORKER_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
_WORKERS_FILE = Path(__file__).resolve().parents[1] / "data" / "workers.yaml"
_CAPABILITY_IDS = frozenset(item.id for item in CAPABILITIES)


class Stage(IntEnum):
    """Capability promotion ladder. A catalogue entry is stage DISCOVERED only."""

    DISCOVERED = 0
    INSTALLED = 1
    EXPOSED = 2
    INTEGRATION_TESTED = 3
    SCIENTIFICALLY_VALIDATED = 4
    PRODUCTION_APPROVED = 5

    @property
    def label(self) -> str:
        return self.name.lower()


_STAGE_BY_LABEL = {stage.label: stage for stage in Stage}


@dataclass(frozen=True, slots=True)
class WorkerManifest:
    id: str
    name: str
    runtime: str
    isolation: str
    network: str
    licensed: bool
    platform: str
    capabilities: tuple[str, ...]
    timeout_s: int
    max_concurrency: int
    stage: Stage
    notes: str

    def __post_init__(self) -> None:
        if type(self.id) is not str or _WORKER_ID.fullmatch(self.id) is None:
            raise ValueError("worker id must match [a-z0-9][a-z0-9._-]{0,63}")
        for field in ("name", "runtime", "platform"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise ValueError(f"{field} must be a non-empty string of at most 200 characters")
        if self.isolation not in ISOLATIONS:
            raise ValueError("isolation must be one of " + ", ".join(sorted(ISOLATIONS)))
        if self.network not in NETWORKS:
            raise ValueError("network must be one of " + ", ".join(sorted(NETWORKS)))
        if type(self.licensed) is not bool:
            raise TypeError("licensed must be boolean")
        capabilities = tuple(self.capabilities)
        if not capabilities or any(item not in _CAPABILITY_IDS for item in capabilities):
            raise ValueError("capabilities must reference registered capability ids")
        if len(set(capabilities)) != len(capabilities):
            raise ValueError("capabilities must be unique")
        if type(self.timeout_s) is not int or not 1 <= self.timeout_s <= 86400:
            raise ValueError("timeout_s must be an integer from 1 to 86400")
        if type(self.max_concurrency) is not int or not 1 <= self.max_concurrency <= 64:
            raise ValueError("max_concurrency must be an integer from 1 to 64")
        if not isinstance(self.stage, Stage):
            raise TypeError("stage must be a Stage")
        if not isinstance(self.notes, str) or len(self.notes) > 600:
            raise ValueError("notes must be a string of at most 600 characters")
        object.__setattr__(self, "capabilities", capabilities)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "runtime": self.runtime,
            "isolation": self.isolation, "network": self.network,
            "licensed": self.licensed, "platform": self.platform,
            "capabilities": list(self.capabilities), "timeout_s": self.timeout_s,
            "max_concurrency": self.max_concurrency, "stage": self.stage.label,
            "stage_index": int(self.stage), "notes": self.notes,
            "installed": self.stage >= Stage.INSTALLED,
            "execution_exposed": self.stage >= Stage.EXPOSED,
            "production_approved": self.stage is Stage.PRODUCTION_APPROVED,
        }


_FIELDS = frozenset({"id", "name", "runtime", "isolation", "network", "licensed",
                     "platform", "capabilities", "timeout_s", "max_concurrency",
                     "stage", "notes"})


def load_workers(path: str | Path | None = None) -> tuple[WorkerManifest, ...]:
    source = Path(path) if path is not None else _WORKERS_FILE
    try:
        document = yaml.safe_load(source.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read worker manifests: {exc}") from None
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid worker manifest YAML: {exc}") from None
    if not isinstance(document, dict) or set(document) != {"workers"} or not isinstance(document["workers"], list):
        raise ValueError("worker manifest file must contain a 'workers' list")
    if not document["workers"]:
        raise ValueError("worker manifest list is empty")
    workers: list[WorkerManifest] = []
    seen: set[str] = set()
    for index, item in enumerate(document["workers"]):
        if not isinstance(item, dict) or set(item) != _FIELDS:
            raise ValueError(f"worker entry {index} must have exactly these fields: {', '.join(sorted(_FIELDS))}")
        stage = item["stage"]
        if not isinstance(stage, str) or stage not in _STAGE_BY_LABEL:
            raise ValueError(f"worker entry {index} has an invalid stage")
        worker = WorkerManifest(
            id=item["id"], name=item["name"], runtime=item["runtime"],
            isolation=item["isolation"], network=item["network"],
            licensed=item["licensed"], platform=item["platform"],
            capabilities=tuple(item["capabilities"]), timeout_s=item["timeout_s"],
            max_concurrency=item["max_concurrency"], stage=_STAGE_BY_LABEL[stage],
            notes=item["notes"],
        )
        if worker.id in seen:
            raise ValueError(f"duplicate worker id: {worker.id}")
        seen.add(worker.id)
        workers.append(worker)
    return tuple(workers)


def list_workers() -> list[dict[str, Any]]:
    return [worker.as_dict() for worker in load_workers()]


def get_worker(worker_id: str) -> WorkerManifest:
    for worker in load_workers():
        if worker.id == worker_id:
            return worker
    raise ValueError(f"unknown worker: {worker_id!r}")
