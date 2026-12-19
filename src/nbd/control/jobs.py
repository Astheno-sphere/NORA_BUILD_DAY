"""Bounded job records and execution for workflow runs and source probes.

Jobs are stored in one JSON file and every transition is appended to the event
log. The job runner executes one job at a time per process and refuses new work
above a fixed pending limit. Jobs are not a durable distributed queue.
"""
from __future__ import annotations

from enum import Enum
import os
from pathlib import Path
import re
import threading
from typing import Any, Callable
from uuid import uuid4

from ..config import settings
from ..science import canonical_json, parse_json
from .events import EventLog

SCHEMA = "nbd.control.jobs.v1"
MAX_JOBS = 200
MAX_PENDING = 8
MAX_PARAM_BYTES = 4096
_JOB_ID = re.compile(r"job-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}\Z")


class JobLimitError(RuntimeError):
    """The pending or active job limit is reached."""


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    REFUSED = "refused"
    FAILED = "failed"

    @property
    def terminal(self) -> bool:
        return self in (JobStatus.SUCCEEDED, JobStatus.REFUSED, JobStatus.FAILED)


def _utcnow() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _actor(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise ValueError("actor must be a non-empty string of at most 80 characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("actor may not contain control characters")
    return value.strip()


class JobStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            data = parse_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"job store is unreadable: {exc}") from None
        if (not isinstance(data, dict) or data.get("schema") != SCHEMA
                or not isinstance(data.get("jobs"), list)):
            raise ValueError("job store is malformed")
        if any(not isinstance(job, dict) or "job_id" not in job for job in data["jobs"]):
            raise ValueError("job store entry is malformed")
        return data["jobs"]

    def _save(self, jobs: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".jobs.{uuid4().hex}.tmp")
        temporary.write_text(canonical_json({"schema": SCHEMA, "jobs": jobs}), encoding="utf-8")
        os.replace(temporary, self.path)

    def create(self, kind: str, params: dict[str, Any] | None = None,
               actor: str = "api") -> dict[str, Any]:
        if kind not in ("workflow_run", "probe", "visual_render"):
            raise ValueError("job kind must be workflow_run, probe or visual_render")
        params = {} if params is None else params
        if not isinstance(params, dict):
            raise TypeError("job params must be a JSON object")
        if len(canonical_json(params).encode("utf-8")) > MAX_PARAM_BYTES:
            raise ValueError("job params exceed the byte budget")
        actor = _actor(actor)
        with self._lock:
            jobs = self._load()
            pending = sum(1 for job in jobs if job.get("status") in ("queued", "running"))
            if pending >= MAX_PENDING:
                raise JobLimitError("pending job limit reached")
            stamp = _utcnow().replace("-", "").replace(":", "").replace("T", "-").replace("Z", "")
            job = {
                "job_id": f"job-{stamp[:15]}-{uuid4().hex[:6]}",
                "kind": kind, "params": params, "actor": actor,
                "status": JobStatus.QUEUED.value, "created": _utcnow(),
                "started": None, "finished": None, "run_id": None,
                "result": {}, "error": None,
            }
            jobs.append(job)
            if len(jobs) > MAX_JOBS:
                keep = [job for job in jobs if job.get("status") not in ("succeeded", "refused", "failed")]
                terminal = [job for job in jobs if job.get("status") in ("succeeded", "refused", "failed")]
                jobs = keep + terminal[-(MAX_JOBS - len(keep)):]
            self._save(jobs)
        return dict(job)

    def update(self, job_id: str, **changes: Any) -> dict[str, Any]:
        allowed = {"status", "started", "finished", "run_id", "result", "error"}
        if set(changes) - allowed:
            raise ValueError("unsupported job field update")
        if "status" in changes and changes["status"] not in {status.value for status in JobStatus}:
            raise ValueError("invalid job status")
        with self._lock:
            jobs = self._load()
            for job in jobs:
                if job.get("job_id") == job_id:
                    job.update(changes)
                    self._save(jobs)
                    return dict(job)
        raise KeyError(job_id)

    def get(self, job_id: str) -> dict[str, Any] | None:
        if not isinstance(job_id, str) or _JOB_ID.fullmatch(job_id) is None:
            return None
        with self._lock:
            for job in self._load():
                if job.get("job_id") == job_id:
                    return dict(job)
        return None

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= MAX_JOBS:
            raise ValueError("limit must be an integer from 1 to 200")
        with self._lock:
            jobs = self._load()
        return [dict(job) for job in reversed(jobs)][:limit]


class JobRunner:
    """Submit and execute bounded jobs with an event trail.

    Workflow and probe functions are injectable for tests. The runner refuses a
    second active job in the same instance instead of growing an unbounded pool.
    """

    def __init__(self, *, out_dir: str | Path | None = None,
                 run_workflow: Callable[..., dict[str, Any]] | None = None,
                 run_probes: Callable[..., list[dict[str, Any]]] | None = None):
        base = Path(out_dir) if out_dir is not None else settings().out_dir
        self.store = JobStore(base / "control" / "jobs.json")
        self.events = EventLog(base / "control" / "events.jsonl")
        self._run_workflow = run_workflow
        self._run_probes = run_probes
        self._active = threading.Lock()

    def submit(self, kind: str, params: dict[str, Any] | None = None,
               actor: str = "api") -> dict[str, Any]:
        job = self.store.create(kind, params, actor)
        self.events.append("job.queued", actor, {"job_id": job["job_id"], "kind": kind})
        return job

    def execute(self, job_id: str) -> dict[str, Any]:
        job = self.store.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job.get("status") != JobStatus.QUEUED.value:
            raise ValueError("job is not queued")
        if not self._active.acquire(blocking=False):
            raise JobLimitError("another job is running")
        try:
            self.store.update(job_id, status=JobStatus.RUNNING.value, started=_utcnow())
            self.events.append("job.started", "runner", {"job_id": job_id, "kind": job["kind"]})
            try:
                status, result, run_id = self._work(job)
            except Exception as exc:  # job failure is stored, never hidden
                error = f"{type(exc).__name__}: {exc}"[:300]
                job = self.store.update(job_id, status=JobStatus.FAILED.value,
                                        finished=_utcnow(), error=error)
                self.events.append("job.failed", "runner", {"job_id": job_id, "error": error})
                return job
            job = self.store.update(job_id, status=status, finished=_utcnow(),
                                    result=result, run_id=run_id)
            self.events.append("job.completed", "runner",
                               {"job_id": job_id, "status": status, "run_id": run_id})
            return job
        finally:
            self._active.release()

    def submit_and_execute(self, kind: str, params: dict[str, Any] | None = None,
                           actor: str = "api") -> dict[str, Any]:
        job = self.submit(kind, params, actor)
        return self.execute(job["job_id"])

    def _work(self, job: dict[str, Any]) -> tuple[str, dict[str, Any], str | None]:
        kind = job["kind"]
        params = job["params"]
        if kind == "workflow_run":
            demo = params.get("demo")
            workflow_params = params.get("params")
            if not isinstance(demo, str) or not demo:
                raise ValueError("workflow_run job needs a demo name")
            if workflow_params is not None and not isinstance(workflow_params, dict):
                raise ValueError("workflow params must be an object")
            if self._run_workflow is not None:
                runner = self._run_workflow
            else:
                from .. import system
                runner = system.run_workflow
            if demo == "all":
                from ..solutions import SOLUTIONS
                if workflow_params is not None:
                    raise ValueError("params are not allowed for demo 'all'")
                targets = list(SOLUTIONS)
            else:
                targets = [demo]
            runs = []
            for name in targets:
                record = runner(name, params=workflow_params if len(targets) == 1 else None)
                runs.append({
                    "run_id": record.get("run_id"), "demo": record.get("demo", name),
                    "all_passed": record.get("all_passed") is True,
                    "refused": record.get("refused"),
                    "data_level": record.get("data_level"),
                })
            passed = all(item["all_passed"] for item in runs)
            return (JobStatus.SUCCEEDED.value if passed else JobStatus.REFUSED.value,
                    {"runs": runs}, runs[-1]["run_id"] if runs else None)
        if kind == "probe":
            if self._run_probes is not None:
                run_probes = self._run_probes
            else:
                from ..connectors import probes
                run_probes = probes.run_all
            results = run_probes()
            if not isinstance(results, list):
                raise ValueError("probe runner returned a non-list result")
            bounded = [
                {"probe": str(item.get("probe", ""))[:80], "status": str(item.get("status", ""))[:20],
                 "detail": str(item.get("detail", ""))[:200], "ms": item.get("ms")}
                for item in results if isinstance(item, dict)
            ]
            return JobStatus.SUCCEEDED.value, {"results": bounded}, None
        if kind == "visual_render":
            from ..visual.scene import SCENE_ID, scene_from_osm_output
            from ..visual.store import VisualStore
            slice_name = params.get("slice")
            scene_id = params.get("scene_id")
            if not isinstance(slice_name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", slice_name):
                raise ValueError("visual_render job needs a slice name")
            if scene_id is not None and (not isinstance(scene_id, str)
                                         or SCENE_ID.fullmatch(scene_id) is None):
                raise ValueError("scene_id must match [a-z0-9][a-z0-9._-]{0,63}")
            osm_dir = settings().out_dir / "osm" / slice_name
            if not osm_dir.is_dir():
                raise ValueError("OSM slice output directory not found")
            store = VisualStore(settings().out_dir)
            manifest = store.render(scene_from_osm_output(osm_dir, scene_id=scene_id))
            integrity = store.verify(manifest["scene_id"])
            summary = {
                "scene_id": manifest["scene_id"], "title": manifest["title"],
                "scene_sha256": manifest["scene_sha256"],
                "evidence_tier": manifest["evidence_tier"],
                "claim_scope": manifest["claim_scope"],
                "operational_approved": False,
            }
            status = (JobStatus.SUCCEEDED.value if integrity.get("integrity_passed")
                      else JobStatus.REFUSED.value)
            return status, {"scene_id": manifest["scene_id"], "scene": summary,
                            "integrity": integrity}, manifest["scene_id"]
        raise ValueError(f"unsupported job kind: {kind!r}")
