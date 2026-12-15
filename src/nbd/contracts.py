"""L1 data contracts: validate every connector frame, store a timestamped Parquet
snapshot, and record schema drift.

The flow is:

    connector -> Pandera contract -> timestamped Parquet -> label -> drift alert

Labels stay owned by the connector/provenance layer. This module never upgrades a
label. A broken contract raises ``ContractError`` and records a ``violation`` drift
event. A valid frame with a changed column set or dtype is stored, and a ``drift``
event is recorded against the last accepted schema.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import pandera as pa
import pandera.pandas as pap
from pandera.typing import Series

from .config import settings

log = logging.getLogger("nbd.contracts")
MAX_SNAPSHOTS = 3
MAX_DRIFT_EVENTS = 200


class ContractError(ValueError):
    """A connector frame does not meet its contract."""


# ------------------------------------------------------------------ Pandera models
class TemperatureContract(pap.DataFrameModel):
    time: Series[pd.Timestamp]
    air_temperature: Series[float] = pap.Field(ge=-60, le=60, nullable=True)

    class Config:
        strict = False
        coerce = True


class SpotPricesContract(pap.DataFrameModel):
    time: Series[pd.Timestamp]
    nok_per_kwh: Series[float] = pap.Field(ge=-5, le=100, nullable=True)

    class Config:
        strict = False
        coerce = True


class PVProductionContract(pap.DataFrameModel):
    time: Series[pd.Timestamp]
    pv_kwh: Series[float] = pap.Field(ge=0, le=1e7, nullable=True)

    class Config:
        strict = False
        coerce = True


class RoadSegmentsContract(pap.DataFrameModel):
    segment_id: Series[object]
    aadt: Series[float] = pap.Field(ge=0, nullable=True)
    speed_limit: Series[float] = pap.Field(ge=0, le=200, nullable=True)
    length_km: Series[float] = pap.Field(ge=0, nullable=True)
    curvature: Series[float] = pap.Field(ge=0, nullable=True)
    tunnel: Series[bool]
    ice_days: Series[float] = pap.Field(ge=0, nullable=True)
    accidents_5y: Series[float] = pap.Field(ge=0, nullable=True)
    measure_cost_mnok: Series[float] = pap.Field(ge=0, nullable=True)

    class Config:
        strict = False
        coerce = True


NVDB_TRAFFIC_VOLUMES = pap.DataFrameSchema(
    {
        "År, gjelder for": pap.Column(float, nullable=True, coerce=True),
        "ÅDT, total": pap.Column(float, nullable=True, coerce=True,
                                 checks=pap.Check.ge(0)),
        "Vegnummer": pap.Column(float, nullable=True, coerce=True),
        "Strekning": pap.Column(float, nullable=True, coerce=True),
        "Fra meter": pap.Column(float, nullable=True, coerce=True),
        "Til meter": pap.Column(float, nullable=True, coerce=True),
    },
    strict=False,
    coerce=True,
)


class SSBPopulationContract(pap.DataFrameModel):
    region: Series[object]
    year: Series[float] = pap.Field(ge=1900, le=2100, nullable=True, coerce=True)
    persons: Series[float] = pap.Field(ge=0, nullable=True, coerce=True)

    class Config:
        strict = False
        coerce = True


class PlaceNamesContract(pap.DataFrameModel):
    place_id: Series[object]
    name: Series[object]
    lat: Series[float] = pap.Field(ge=-90, le=90, nullable=True, coerce=True)
    lon: Series[float] = pap.Field(ge=-180, le=180, nullable=True, coerce=True)

    class Config:
        strict = False
        coerce = True


class AddressesContract(pap.DataFrameModel):
    address_id: Series[object]
    address_text: Series[object]
    lat: Series[float] = pap.Field(ge=-90, le=90, nullable=True, coerce=True)
    lon: Series[float] = pap.Field(ge=-180, le=180, nullable=True, coerce=True)

    class Config:
        strict = False
        coerce = True


class LocationforecastContract(pap.DataFrameModel):
    time: Series[pd.Timestamp]
    air_temperature: Series[float] = pap.Field(ge=-60, le=60, nullable=True, coerce=True)
    wind_speed: Series[float] = pap.Field(ge=0, le=100, nullable=True, coerce=True)
    precipitation_mm: Series[float] = pap.Field(ge=0, nullable=True, coerce=True)

    class Config:
        strict = False
        coerce = True


def _validate_id_column(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    _check_columns(frame, {"id"}, name)
    if len(frame) and frame["id"].isna().any():
        raise ContractError(f"{name}: null id")
    return frame


def _check_tz(df: pd.DataFrame, col: str) -> None:
    if col not in df.columns:
        raise ContractError(f"missing column {col!r}")
    if not isinstance(df[col].dtype, pd.DatetimeTZDtype):
        raise ContractError(f"{col} must be tz-aware datetime, got {df[col].dtype}")


def _check_columns(df: pd.DataFrame, required: set[str], name: str) -> None:
    missing = sorted(required - set(df.columns))
    if missing:
        raise ContractError(f"{name}: missing columns {missing}")


def _validate_traffic_points(df: pd.DataFrame) -> pd.DataFrame:
    _check_columns(df, {"id", "name", "lat", "lon"}, "traffic_points")
    if len(df):
        if df["id"].isna().any():
            raise ContractError("traffic_points: null id")
        lat = pd.to_numeric(df["lat"], errors="coerce")
        lon = pd.to_numeric(df["lon"], errors="coerce")
        if lat.isna().any() or lon.isna().any():
            raise ContractError("traffic_points: non-numeric lat/lon")
        if not lat.between(-90, 90).all() or not lon.between(-180, 180).all():
            raise ContractError("traffic_points: lat/lon outside valid range")
    return df


def _validate_traffic_hourly(df: pd.DataFrame) -> pd.DataFrame:
    _check_columns(df, {"time", "volume"}, "traffic_hourly")
    if len(df):
        _check_tz(df, "time")
        vol = pd.to_numeric(df["volume"], errors="coerce")
        if vol.isna().any() or (vol < 0).any():
            raise ContractError("traffic_hourly: volume must be non-negative and numeric")
    return df


def _validate_ais(df: pd.DataFrame) -> pd.DataFrame:
    required = {"mmsi", "timestamp", "lon", "lat", "sog", "cog", "ship_type"}
    _check_columns(df, required, "barentswatch_ais")
    if len(df):
        if df["mmsi"].isna().any():
            raise ContractError("barentswatch_ais: null mmsi")
        lat = pd.to_numeric(df["lat"], errors="coerce")
        lon = pd.to_numeric(df["lon"], errors="coerce")
        sog = pd.to_numeric(df["sog"], errors="coerce")
        if lat.dropna().empty or lon.dropna().empty:
            raise ContractError("barentswatch_ais: missing positions")
        if not lat.dropna().between(-90, 90).all() or not lon.dropna().between(-180, 180).all():
            raise ContractError("barentswatch_ais: position outside valid range")
        if len(sog.dropna()) and not sog.dropna().between(0, 102.3).all():
            raise ContractError("barentswatch_ais: SOG outside 0..102.3 kn")
    return df


def _validate_entur(df: pd.DataFrame) -> pd.DataFrame:
    required = {"service_journey_id", "line", "aimed_utc", "expected_utc", "delay_s"}
    _check_columns(df, required, "entur_departures")
    if len(df):
        if df["service_journey_id"].isna().any():
            raise ContractError("entur_departures: null service_journey_id")
    return df


def _validate_brreg(rec: Any) -> dict:
    if not isinstance(rec, dict):
        raise ContractError("brreg_lookup: record must be a mapping")
    if not str(rec.get("orgnr") or "").strip():
        raise ContractError("brreg_lookup: missing orgnr")
    if not str(rec.get("name") or "").strip():
        raise ContractError("brreg_lookup: missing name")
    return rec


def validate_frame(name: str, frame: Any) -> Any:
    """Validate one connector output. Raises ContractError on any violation."""
    if name == "brreg_lookup":
        return _validate_brreg(frame)
    if not isinstance(frame, pd.DataFrame):
        raise ContractError(f"{name}: expected a DataFrame, got {type(frame).__name__}")
    try:
        # Validate on a schema copy, then return the original frame: Pandera's
        # coerce=True strips timezone information from timestamp columns.
        if name == "temperature":
            _check_columns(frame, {"time", "air_temperature"}, name)
            _check_tz(frame, "time")
            TemperatureContract.validate(frame, lazy=True)
            return frame
        if name == "spot_prices":
            _check_columns(frame, {"time", "nok_per_kwh"}, name)
            _check_tz(frame, "time")
            SpotPricesContract.validate(frame, lazy=True)
            return frame
        if name == "pv_production":
            _check_columns(frame, {"time", "pv_kwh"}, name)
            _check_tz(frame, "time")
            PVProductionContract.validate(frame, lazy=True)
            return frame
        if name == "nvdb_traffic_volumes":
            _check_columns(frame, {"id", "År, gjelder for", "ÅDT, total", "Vegnummer",
                                    "Strekning", "Fra meter", "Til meter"}, name)
            NVDB_TRAFFIC_VOLUMES.validate(frame, lazy=True)
            return frame
        if name == "road_segments":
            _check_columns(frame, {"segment_id", "aadt", "speed_limit", "length_km", "curvature",
                                    "tunnel", "ice_days", "accidents_5y", "measure_cost_mnok"}, name)
            RoadSegmentsContract.validate(frame, lazy=True)
            return frame
        if name == "nvdb_accidents":
            return _validate_id_column(frame, name)
        if name == "nvdb_objects":
            return _validate_id_column(frame, name)
        if name == "traffic_points":
            return _validate_traffic_points(frame)
        if name == "traffic_hourly":
            return _validate_traffic_hourly(frame)
        if name == "barentswatch_ais":
            return _validate_ais(frame)
        if name == "entur_departures":
            return _validate_entur(frame)
        if name == "ssb_population":
            _check_columns(frame, {"region", "year", "persons"}, name)
            SSBPopulationContract.validate(frame, lazy=True)
            return frame
        if name == "kartverket_place_names":
            _check_columns(frame, {"place_id", "name", "object_type", "municipality",
                                   "municipality_number", "county", "lat", "lon"}, name)
            PlaceNamesContract.validate(frame, lazy=True)
            return frame
        if name == "kartverket_addresses":
            _check_columns(frame, {"address_id", "address_text", "postcode", "post_place",
                                   "municipality", "municipality_number", "lat", "lon"}, name)
            AddressesContract.validate(frame, lazy=True)
            return frame
        if name == "met_locationforecast":
            _check_columns(frame, {"time", "lat", "lon", "air_temperature", "wind_speed",
                                   "precipitation_mm", "symbol_code"}, name)
            _check_tz(frame, "time")
            LocationforecastContract.validate(frame, lazy=True)
            return frame
    except ContractError:
        raise
    except Exception as exc:  # pandera SchemaError / SchemaErrors and coercion errors
        raise ContractError(f"{name}: {exc}") from exc
    raise ContractError(f"unknown contract {name!r}")


# ------------------------------------------------------------- timestamped store
def _root() -> Path:
    return settings().cache_dir / "contracts"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(at: datetime) -> str:
    return at.strftime("%Y%m%dT%H%M%S%fZ")


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _record_drift(event: dict[str, Any]) -> None:
    path = _root() / "drift.json"
    events = _read_json(path, [])
    if not isinstance(events, list):
        events = []
    events.append(event)
    _write_json(path, events[-MAX_DRIFT_EVENTS:])


def _parquet_safe(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            values = out[col].dropna()
            if any(isinstance(v, (list, dict, tuple, set)) for v in values):
                out[col] = out[col].map(
                    lambda v: json.dumps(v, ensure_ascii=False, default=str)
                    if isinstance(v, (list, dict, tuple, set)) else v
                ).astype(str)
    return out


def _save_snapshot(name: str, frame: pd.DataFrame, at: datetime, source: str) -> str | None:
    if not isinstance(frame, pd.DataFrame):
        return None
    folder = _root() / "frames" / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_stamp(at)}.parquet"
    try:
        _parquet_safe(frame).to_parquet(path, index=False)
    except Exception as exc:  # pragma: no cover - fallback for exotic object columns
        log.warning("parquet snapshot failed for %s: %s", name, exc)
        path.unlink(missing_ok=True)
        return None
    old = sorted(folder.glob("*.parquet"))
    for stale in old[:-MAX_SNAPSHOTS]:
        stale.unlink(missing_ok=True)
    try:
        return str(path.relative_to(_root()))
    except ValueError:
        return str(path)


def _dtype_family(dtype: Any) -> str:
    text = str(dtype)
    if "datetime64" in text:
        return "datetime"
    if text.startswith(("int", "uint", "float", "Int", "UInt", "Float")):
        return "number"
    if text in ("object", "string", "str"):
        return "string"
    if text in ("bool", "boolean"):
        return "bool"
    return text.split("[")[0]


def _schema_diff(prev: dict[str, str], now: dict[str, str]) -> str:
    added = sorted(set(now) - set(prev))
    removed = sorted(set(prev) - set(now))
    changed = sorted(k for k in set(prev) & set(now) if prev[k] != now[k])
    parts = []
    if added:
        parts.append(f"added {added}")
    if removed:
        parts.append(f"removed {removed}")
    if changed:
        parts.append("dtype changed " + ", ".join(f"{k}: {prev[k]} -> {now[k]}" for k in changed))
    return "; ".join(parts)


def validate_and_store(name: str, frame: Any, source: str = "", subject: str = "") -> Any:
    """Validate, save a timestamped Parquet snapshot and update the manifest.

    Violations raise ContractError. A valid frame with a changed schema records a
    drift alert and is still stored, so the next run sees the new shape.
    """
    at = _now()
    iso = at.isoformat(timespec="seconds").replace("+00:00", "Z")
    try:
        clean = validate_frame(name, frame)
    except ContractError as exc:
        _record_drift({"at": iso, "contract": name, "kind": "violation",
                       "source": str(source), "subject": str(subject),
                       "detail": str(exc)[:800]})
        raise

    snapshot = None
    columns: dict[str, str] = {}
    schema_types: dict[str, str] = {}
    rows = 0
    if isinstance(clean, pd.DataFrame):
        columns = {str(c): str(dtype) for c, dtype in clean.dtypes.items()}
        schema_types = {str(c): _dtype_family(dtype) for c, dtype in clean.dtypes.items()}
        rows = int(len(clean))
        snapshot = _save_snapshot(name, clean, at, source)
    else:
        columns = {str(k): type(v).__name__ for k, v in clean.items()}
        schema_types = {str(k): _dtype_family(type(v).__name__) for k, v in clean.items()}
        rows = 1

    manifest_path = _root() / "manifest.json"
    manifest = _read_json(manifest_path, {"schema_version": 1, "contracts": {}})
    if not isinstance(manifest, dict) or not isinstance(manifest.get("contracts"), dict):
        manifest = {"schema_version": 1, "contracts": {}}
    previous = manifest["contracts"].get(name)
    if isinstance(previous, dict) and previous.get("schema"):
        diff = _schema_diff(previous["schema"], schema_types)
        if diff:
            _record_drift({"at": iso, "contract": name, "kind": "drift",
                           "source": str(source), "subject": str(subject),
                           "detail": diff[:800]})
    snapshots = []
    if isinstance(previous, dict) and isinstance(previous.get("snapshots"), list):
        snapshots = list(previous["snapshots"])
    if snapshot:
        snapshots.append(snapshot)
        snapshots = snapshots[-MAX_SNAPSHOTS:]
    fingerprint = hashlib.sha1(
        json.dumps(schema_types, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    manifest["schema_version"] = 1
    manifest["updated_at"] = iso
    manifest["contracts"][name] = {
        "last_validated_utc": iso,
        "last_source": str(source),
        "subject": str(subject),
        "rows": rows,
        "columns": columns,
        "schema": schema_types,
        "fingerprint": fingerprint,
        "latest_snapshot": snapshot or (previous or {}).get("latest_snapshot"),
        "snapshots": snapshots,
    }
    _write_json(manifest_path, manifest)
    return clean


def load_latest_frame(name: str) -> pd.DataFrame | None:
    """Read the newest validated Parquet snapshot for one contract."""
    entry = _read_json(_root() / "manifest.json", {}).get("contracts", {}).get(name)
    if not isinstance(entry, dict):
        return None
    rel = entry.get("latest_snapshot")
    if not rel:
        return None
    path = (_root() / rel).resolve()
    if _root().resolve() not in path.parents or not path.is_file():
        return None
    try:
        return pd.read_parquet(path)
    except Exception:
        return None


def drift_events(limit: int = 50) -> list[dict[str, Any]]:
    events = _read_json(_root() / "drift.json", [])
    if not isinstance(events, list):
        return []
    return events[-max(1, int(limit)):]


def status() -> dict[str, Any]:
    """Manifest summary and recent drift alerts for CLI and docs."""
    manifest = _read_json(_root() / "manifest.json", {"contracts": {}})
    contracts = manifest.get("contracts", {}) if isinstance(manifest, dict) else {}
    events = _read_json(_root() / "drift.json", [])
    if not isinstance(events, list):
        events = []
    return {
        "updated_at": manifest.get("updated_at") if isinstance(manifest, dict) else None,
        "contracts": contracts,
        "count": len(contracts),
        "drift_count": len(events),
        "drift": events[-20:],
    }


# ------------------------------------------------------------------- decorator
def contracted(contract_name: str,
               name_resolver: Callable[[tuple, dict, str], str] | None = None):
    """Wrap a live connector so every returned frame passes its contract."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            result = fn(*args, **kwargs)
            if contract_name == "brreg_lookup":
                rec, src = result
                if rec is not None:
                    validate_and_store("brreg_lookup", rec, src, fn.__name__)
                return result
            df, src = result
            key = name_resolver(args, kwargs, str(src)) if name_resolver else contract_name
            clean = validate_and_store(key, df, src, fn.__name__)
            return clean, src
        return wrapped
    return decorate
