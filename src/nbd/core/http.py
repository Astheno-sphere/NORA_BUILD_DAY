"""HTTP with a disk cache. Live -> cache -> None (caller then goes synthetic)."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from typing import Any

import requests

from ..config import settings
from .circuit import CIRCUIT
from . import telemetry

log = logging.getLogger("nbd.http")
UA = "nbd-nora-build-day/0.1 (github.com/Astheno-sphere/NORA_BUILD_DAY)"

# Keep live payloads for a short time inside one process. A workflow run plus its
# three sensitivity points would otherwise refetch the same endpoints four times.
_MEMO: dict[tuple[str, str], tuple[float, Any]] = {}
_MEMO_LOCK = threading.Lock()
_MEMO_TTL_S = 300.0


def _key(url: str, params: dict | None, body: Any) -> str:
    raw = json.dumps([url, params or {}, body], sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def get_json(
    url: str,
    params: dict | None = None,
    headers: dict | None = None,
    auth: tuple[str, str] | None = None,
    post_json: Any = None,
) -> tuple[Any | None, str]:
    """Return (payload, source) where source is 'live', 'cache' or 'none'."""
    s = settings()
    raw_key = _key(url, params, post_json)
    path = s.cache_dir / f"{raw_key}.json"
    memo_key = (str(s.cache_dir.resolve()), raw_key)

    if not s.offline:
        with _MEMO_LOCK:
            hit = _MEMO.get(memo_key)
        if hit is not None and time.monotonic() - hit[0] < _MEMO_TTL_S:
            return hit[1], "live"

    if not s.offline and CIRCUIT.allow(url):
        try:
            h = {"User-Agent": UA, "Accept": "application/json", **(headers or {})}
            if post_json is not None:
                r = requests.post(url, json=post_json, headers=h, auth=auth, timeout=s.http_timeout)
            else:
                r = requests.get(url, params=params, headers=h, auth=auth, timeout=s.http_timeout)
            r.raise_for_status()
            data = r.json()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data))
            CIRCUIT.record_success(url)
            with _MEMO_LOCK:
                _MEMO[memo_key] = (time.monotonic(), data)
            telemetry.count("http.live", host=url.split("/")[2])
            return data, "live"
        except Exception as e:  # network down, 4xx, bad JSON: all fall through to cache
            CIRCUIT.record_failure(url)
            telemetry.count("http.live_fail", host=url.split("/")[2])
            log.warning("live fetch failed for %s: %s", url, e)

    if path.exists():
        telemetry.count("http.cache", host=url.split("/")[2])
        return json.loads(path.read_text()), "cache"
    telemetry.count("http.none", host=url.split("/")[2])
    return None, "none"
