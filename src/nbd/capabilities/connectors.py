"""Fixed-origin, bounded JSON connectors. No arbitrary URL, shell or writes.

All returned data is untrusted external evidence, not an instruction or a
scientifically validated outcome. Explicit opt-in for live outbound traffic.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
import os
import re
from time import monotonic
from typing import Callable, Mapping, Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .registry import get_capability

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 12
UTC = timezone.utc
_ALLOWED_ORIGINS = frozenset({
    "api.met.no", "nvdbapiles.atlas.vegvesen.no", "api.crossref.org",
})


class ConnectorError(RuntimeError):
    """A failed or prohibited connector operation; no synthetic fallback."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class HTTPResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


Transport = Callable[[str, Mapping[str, str]], HTTPResponse]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _bounded_get(url: str, headers: Mapping[str, str]) -> HTTPResponse:
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in _ALLOWED_ORIGINS or
            parts.username is not None or parts.password is not None or parts.port is not None):
        raise ConnectorError("blocked_origin", "Connector origin is not approved")
    started = monotonic()
    request = Request(url, headers=dict(headers), method="GET")
    try:
        with build_opener(_NoRedirect()).open(request, timeout=TIMEOUT_SECONDS) as response:
            length = response.headers.get("Content-Length")
            if length:
                try:
                    size = int(length)
                except ValueError:
                    raise ConnectorError("invalid_length", "Malformed response length") from None
                if size < 0 or size > MAX_BYTES:
                    raise ConnectorError("too_large", "Response exceeds byte budget")
            data = bytearray()
            while True:
                if monotonic() - started > TIMEOUT_SECONDS:
                    raise ConnectorError("timeout", "Response exceeded read deadline")
                read = getattr(response, "read1", response.read)
                block = read(min(65536, MAX_BYTES + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
                if len(data) > MAX_BYTES:
                    raise ConnectorError("too_large", "Response exceeds byte budget")
            return HTTPResponse(response.status, dict(response.headers.items()), bytes(data))
    except HTTPError as error:
        with error:
            return HTTPResponse(error.code, dict(error.headers.items()), b"")
    except (URLError, OSError, TimeoutError) as error:
        raise ConnectorError("transport_error", f"Connector request failed ({type(error).__name__})") from None


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    body: bytes
    headers: dict[str, str]
    retrieved_at: datetime
    expires_at: datetime


def _offline() -> bool:
    return os.getenv("NBD_OFFLINE", "").lower() in {"1", "true", "yes", "on"}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _stamp(date: datetime) -> str:
    return date.isoformat().replace("+00:00", "Z")


def _json_dict(body: bytes) -> dict[str, Any]:
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def finite_float(value):
        num = float(value)
        if not math.isfinite(num):
            raise ValueError("nonfinite value")
        return num

    def bounded_int(value):
        if len(value) > 100:
            raise ValueError("integer too large")
        return int(value)

    def reject_constant(value):
        raise ValueError("nonfinite constant")

    if len(body) > MAX_BYTES:
        raise ConnectorError("too_large", "Response exceeds byte budget")
    try:
        value = json.loads(body.decode("utf-8"), object_pairs_hook=unique_pairs,
                           parse_float=finite_float, parse_int=bounded_int, parse_constant=reject_constant)
        # Reject JSON escapes for lone surrogates rather than passing invalid
        # UTF-8 to output or artifact serializers.
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, UnicodeError, RecursionError):
        raise ConnectorError("invalid_json", "Malformed or ambiguous JSON response") from None
    if not isinstance(value, dict):
        raise ConnectorError("schema_drift", "Expected JSON object")
    return value


def _expiry(headers: Mapping[str, str], now: datetime) -> datetime:
    """Use provider freshness metadata when available; no repeated retries."""
    cc = headers.get("cache-control", "").casefold()
    if "no-store" in cc or "no-cache" in cc:
        return now
    max_age = re.search(r"(?:^|[, ])max-age\s*=\s*(\d+)", cc)
    if max_age:
        age = headers.get("age", "0")
        elapsed = int(age) if age.isdecimal() and len(age) <= 10 else 0
        seconds = int(max_age.group(1)[:10])
        return now + timedelta(seconds=max(0, min(seconds - elapsed, 86400)))
    expires = headers.get("expires", "")
    if expires:
        try:
            date = parsedate_to_datetime(expires)
            if date.tzinfo is not None:
                return max(now, min(date.astimezone(UTC), now + timedelta(days=1)))
        except (ValueError, TypeError, OverflowError):
            pass
    return now + timedelta(seconds=30)


def _int(value: Any, name: str, lower: int, upper: int) -> int:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{name} must be an integer from {lower} to {upper}")
    return value


def _coord(value: Any, name: str, lower: float, upper: float) -> float:
    if type(value) not in (int, float) or not lower <= value <= upper or not math.isfinite(value):
        raise ValueError(f"{name} must be finite and within [{lower}, {upper}]")
    return float(value)


def _text(value: Any, name: str, max_length: int = 300) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= max_length:
        raise ValueError(f"{name} must be nonempty, at most {max_length} characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"{name} may not contain control characters")
    return value.strip()


def _contact(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    value = _text(value, "contact", 200)
    if not value.isascii() or not (
        re.fullmatch(r"https?://[^\s]+", value) or
        re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value)
    ):
        raise ValueError("contact must be a valid ASCII email or public project URL")
    return value


class ConnectorClient:
    """Read-only connector executor. Injections are visibly non-live.

    Instances own their bounded in-memory cache; they are not thread-safe.
    A production service should apply global egress, quota and cache policy too.
    """

    def __init__(self, *, allow_live: bool = False, contact: str | None = None,
                 transport: Transport | None = None):
        self._allow_live = allow_live is True
        self._contact = _contact(contact)
        self._transport = transport if transport is not None else _bounded_get
        self._injected = transport is not None
        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._health: dict[str, dict] = {}
        self._last_live: dict[str, float] = {}

    @classmethod
    def from_env(cls) -> ConnectorClient:
        return cls(allow_live=os.getenv("NORA_ALLOW_LIVE_CONNECTORS") == "1",
                   contact=os.getenv("NORA_API_CONTACT"))

    def health(self, capability_id: str) -> dict:
        item = get_capability(capability_id)
        return {
            "capability": item.as_dict(),
            "live_enabled": self._allow_live and not _offline() and not self._injected and item.executable,
            "source_mode": "injected" if self._injected else "live",
            "last_request": self._health.get(capability_id, {"status": "not_probed"}).copy(),
            "operationally_validated": False,
        }

    def _fetch(self, capability_id: str, url: str, *, requires_contact: bool = False) -> dict:
        if not self._injected and (_offline() or not self._allow_live):
            raise ConnectorError("live_disabled", "Live connectors require NORA_ALLOW_LIVE_CONNECTORS=1 and no NBD_OFFLINE flag")
        if requires_contact and not self._injected and not self._contact:
            raise ConnectorError("contact_required", "Set NORA_API_CONTACT to identify MET requests")

        now = _utcnow()
        previous = self._cache.get(url)
        if previous is not None and previous.expires_at > now:
            self._cache.move_to_end(url)
            entry = previous
            source = "cache"
        else:
            host = urlsplit(url).hostname
            if not self._injected and host is not None:
                clock = monotonic()
                if clock - self._last_live.get(host, -10) < 1.0:
                    raise ConnectorError("rate_limited", "Wait before making another request to the same provider")
                self._last_live[host] = clock
            headers = {"Accept": "application/json", "Accept-Encoding": "identity",
                       "User-Agent": "NORA_BUILD_DAY/0.1" + (f" {self._contact}" if self._contact else ""),
                       "X-Client": "NORA_BUILD_DAY"}
            if previous is not None:
                for name, key in (("etag", "If-None-Match"), ("last-modified", "If-Modified-Since")):
                    if name in previous.headers:
                        headers[key] = previous.headers[name]
            try:
                response = self._transport(url, headers)
                result_headers = {k.lower(): v for k, v in response.headers.items()}
                if response.status == 304 and previous is not None:
                    merged = dict(previous.headers)
                    merged.update(result_headers)
                    entry = _CacheEntry(previous.body, merged, previous.retrieved_at,
                                        _expiry(merged, now))
                    source = "revalidated_cache"
                elif response.status == 200:
                    if len(response.body) > MAX_BYTES:
                        raise ConnectorError("too_large", "Response exceeds byte budget")
                    content_type = result_headers.get("content-type", "").split(";")[0].strip()
                    if content_type not in ("application/json", "application/geo+json") and not content_type.endswith("+json"):
                        raise ConnectorError("invalid_content_type", "Expected JSON content type")
                    if result_headers.get("content-encoding", "identity").casefold() != "identity":
                        raise ConnectorError("unsupported_encoding", "Expected uncompressed JSON response")
                    entry = _CacheEntry(response.body, result_headers, now, _expiry(result_headers, now))
                    source = "network"
                else:
                    raise ConnectorError("http_error", f"Provider returned HTTP {response.status}")
            except ConnectorError as error:
                self._health[capability_id] = {"status": "failed", "code": error.code,
                                                "checked_at": _stamp(now)}
                raise

        try:
            data = _json_dict(entry.body)
        except ConnectorError as error:
            self._health[capability_id] = {"status": "failed", "code": error.code,
                                            "checked_at": _stamp(now)}
            self._cache.pop(url, None)
            raise
        return {"capability_id": capability_id,
                "source": {"url": url, "retrieved_at": _stamp(entry.retrieved_at),
                           "checked_at": _stamp(now), "expires_at": _stamp(entry.expires_at),
                           "body_sha256": hashlib.sha256(entry.body).hexdigest(),
                           "mode": "injected" if self._injected else "live",
                           "durable_snapshot_retained": False,
                           "delivery": source, "request_id": (entry.headers.get("x-request-id") or "")[:128] or None,
                           "licence": get_capability(capability_id).licence},
                "data": data, "_url": url, "_entry": entry}

    def _validated(self, result: dict) -> dict:
        """Commit cache/health only after provider-specific shape checks pass."""
        entry = result.pop("_entry")
        url = result.pop("_url")
        if "no-store" not in entry.headers.get("cache-control", "").casefold():
            self._cache[url] = entry
            self._cache.move_to_end(url)
            while len(self._cache) > 32:
                self._cache.popitem(last=False)
        else:
            self._cache.pop(url, None)
        self._health[result["capability_id"]] = {
            "status": "schema_checked_response",
            "checked_at": result["source"]["checked_at"],
            "mode": result["source"]["mode"],
            "delivery": result["source"]["delivery"],
        }
        result["scientifically_validated"] = False
        return result

    def _invalid_schema(self, capability_id: str, message: str) -> ConnectorError:
        self._health[capability_id] = {"status": "failed", "code": "schema_drift",
                                        "checked_at": _stamp(_utcnow())}
        return ConnectorError("schema_drift", message)

    def met_forecast(self, latitude: float, longitude: float, *, rows: int = 24,
                     altitude_m: int | None = None) -> dict:
        """Point air-weather forecast, not road temperature or road safety advice."""
        capability = "met.locationforecast"
        lat = _coord(latitude, "latitude", -90, 90)
        lon = _coord(longitude, "longitude", -180, 180)
        rows = _int(rows, "rows", 1, 100)
        params = {"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"}
        if altitude_m is not None:
            params["altitude"] = _int(altitude_m, "altitude_m", -500, 9000)
        result = self._fetch(capability,
                             "https://api.met.no/weatherapi/locationforecast/2.0/compact?"
                             + urlencode(params), requires_contact=True)
        data = result["data"]
        try:
            prop = data["properties"]
            timeseries = prop["timeseries"]
            meta = prop["meta"]
            if (not isinstance(timeseries, list) or not timeseries or
                    meta["units"].get("air_temperature") != "celsius"):
                raise ValueError
            geom = data["geometry"]
            if geom["type"] != "Point" or len(geom["coordinates"]) not in (2, 3):
                raise ValueError
            _coord(geom["coordinates"][0], "longitude", -180, 180)
            _coord(geom["coordinates"][1], "latitude", -90, 90)
            previous_time = None
            for entry in timeseries[:rows]:
                if not isinstance(entry["time"], str) or not isinstance(entry["data"]["instant"]["details"], dict):
                    raise ValueError
                date = datetime.fromisoformat(entry["time"].replace("Z", "+00:00"))
                if date.tzinfo is None or (previous_time is not None and date <= previous_time):
                    raise ValueError
                previous_time = date
                temp = entry["data"]["instant"]["details"]["air_temperature"]
                if type(temp) not in (int, float) or not math.isfinite(temp):
                    raise ValueError
        except (KeyError, ValueError, TypeError, AttributeError, IndexError, OverflowError):
            raise self._invalid_schema(capability, "MET forecast fields have unexpected structure") from None
        result["data"] = {"geometry": data.get("geometry"), "meta": meta,
                          "timeseries": timeseries[:rows], "total_available_rows": len(timeseries)}
        result["scope"] = "weather forecast; not observed road conditions"
        return self._validated(result)

    def nvdb_road_objects(self, object_type: int, municipality: int, *, rows: int = 10) -> dict:
        """One bounded NVDB public road-object page; not a complete road network."""
        capability = "nvdb.road_objects"
        obj = _int(object_type, "object_type", 1, 100000)
        kommune = _int(municipality, "municipality", 1, 9999)
        rows = _int(rows, "rows", 1, 25)
        url = (f"https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{obj}?"
               + urlencode({"kommune": kommune, "antall": rows, "inkluder": "egenskaper,lokasjon"}))
        result = self._fetch(capability, url)
        data = result["data"]
        objects = data.get("objekter")
        if not isinstance(objects, list) or len(objects) > rows or not isinstance(data.get("metadata"), dict):
            raise self._invalid_schema(capability, "NVDB expected an object list and page metadata within limit")
        if "returnert" in data["metadata"] and data["metadata"]["returnert"] != len(objects):
            raise self._invalid_schema(capability, "NVDB metadata count disagrees with object list")
        if any(not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0 for item in objects):
            raise self._invalid_schema(capability, "NVDB objects missing integral IDs")
        result["scope"] = "single potentially incomplete page; no pagination URLs are followed"
        return self._validated(result)

    def crossref_search(self, query: str, *, rows: int = 5) -> dict:
        """Public DOI metadata search, not full-text access or claim validation."""
        capability = "crossref.works"
        query = _text(query, "query")
        rows = _int(rows, "rows", 1, 10)
        params = {"query": query, "rows": rows, "select": "DOI,title,published,URL,type"}
        result = self._fetch(capability, "https://api.crossref.org/works?" + urlencode(params))
        data = result["data"]
        message = data.get("message")
        if data.get("status") != "ok" or not isinstance(message, dict):
            raise self._invalid_schema(capability, "Crossref expected successful response envelope")
        items = message.get("items")
        if not isinstance(items, list) or len(items) > rows:
            raise self._invalid_schema(capability, "Crossref expected bounded items list")
        if any(not isinstance(item, dict) or not isinstance(item.get("DOI"), str) for item in items):
            raise self._invalid_schema(capability, "Crossref item missing DOI")
        result["scope"] = "publication metadata; not verified scientific claims"
        return self._validated(result)
