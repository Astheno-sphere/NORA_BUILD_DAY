"""HTTP with a disk cache. Live -> cache -> None (caller then goes synthetic)."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

import requests

from ..config import settings
from .circuit import CIRCUIT

log = logging.getLogger("nbd.http")
UA = "nbd-nora-build-day/0.1 (github.com/Astheno-sphere/NORA_BUILD_DAY)"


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
    path = s.cache_dir / f"{_key(url, params, post_json)}.json"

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
            return data, "live"
        except Exception as e:  # network down, 4xx, bad JSON: all fall through to cache
            CIRCUIT.record_failure(url)
            log.warning("live fetch failed for %s: %s", url, e)

    if path.exists():
        return json.loads(path.read_text()), "cache"
    return None, "none"
