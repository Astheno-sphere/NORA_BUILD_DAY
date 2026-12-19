"""Engine observability: spans and counters written as JSONL, summarised on demand.

No external collector. One file per process day under `<cache>/telemetry/`. A span records
name, duration, status and flat attributes. Failures inside a span are recorded and re-raised.
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from ..config import settings

_LOCK = threading.Lock()


def _file() -> Path:
    p = settings().cache_dir / "telemetry" / f"{datetime.now(timezone.utc):%Y%m%d}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _emit(rec: dict) -> None:
    try:
        with _LOCK, _file().open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")
    except OSError:  # telemetry never breaks a run
        pass


@contextmanager
def span(name: str, **attrs: Any) -> Iterator[dict]:
    """Time a block. Mutate the yielded dict to add attributes after the work is done."""
    extra: dict[str, Any] = {}
    t0 = time.perf_counter()
    status = "ok"
    try:
        yield extra
    except BaseException as exc:
        status = f"error:{type(exc).__name__}"
        raise
    finally:
        _emit({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "kind": "span",
               "name": name, "ms": round((time.perf_counter() - t0) * 1000, 2), "status": status,
               "attrs": {**attrs, **extra}})


def count(name: str, n: int = 1, **attrs: Any) -> None:
    _emit({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "kind": "count",
           "name": name, "n": n, "attrs": attrs})


def summary(days: int = 1) -> dict:
    """Per span name: calls, errors, p50 and p95 ms. Per counter: total."""
    root = settings().cache_dir / "telemetry"
    files = sorted(root.glob("*.jsonl"))[-days:] if root.exists() else []
    spans: dict[str, list[float]] = {}
    errors: dict[str, int] = {}
    counts: dict[str, int] = {}
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r["kind"] == "span":
                spans.setdefault(r["name"], []).append(r["ms"])
                errors[r["name"]] = errors.get(r["name"], 0) + (r["status"] != "ok")
            else:
                counts[r["name"]] = counts.get(r["name"], 0) + r.get("n", 1)

    def q(xs: list[float], p: float) -> float:
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(p * len(xs)))]

    return {"spans": {k: {"calls": len(v), "errors": errors[k], "p50_ms": q(v, 0.5), "p95_ms": q(v, 0.95)}
                      for k, v in sorted(spans.items())},
            "counters": dict(sorted(counts.items())), "files": [f.name for f in files]}
