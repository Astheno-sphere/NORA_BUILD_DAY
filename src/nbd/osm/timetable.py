"""Join Entur ferry departures to the OSM quay arrival time.

The OSM ferry way gives the crossing duration. Entur gives the next planned or
real-time departure from Molde ferjekai. The wait is the gap between the road
arrival at the quay and that departure. If Entur is offline and no cache exists,
the caller keeps the labelled OSM interval / 2 assumption.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ..connectors import live

MOLDE_FERRY_STOP = "NSR:StopPlace:40439"
FURNESET_FERRY_STOP = "NSR:StopPlace:39508"
FERRY_LINE = "1070"
FERRY_DESTINATION = "Furneset"
TIMETABLE_CACHE = Path(".cache/osm/entur_molde_departures.json")


def _as_utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _read_cache(path: Path, stop_place_id: str) -> pd.DataFrame | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if payload.get("stop_place_id") != stop_place_id:
        return None
    rows = payload.get("departures") or []
    if not rows:
        return None
    df = pd.DataFrame(rows)
    for col in ("aimed_utc", "expected_utc"):
        if col in df:
            df[col] = pd.to_datetime(df[col], utc=True, errors="coerce")
    return df


def _write_cache(path: Path, stop_place_id: str, df: pd.DataFrame, source: str) -> None:
    if df.empty:
        return
    rows = []
    for row in df.to_dict(orient="records"):
        item = {}
        for key, value in row.items():
            if isinstance(value, pd.Timestamp):
                item[key] = value.isoformat()
            elif pd.isna(value):
                item[key] = None
            else:
                item[key] = value
        rows.append(item)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "stop_place_id": stop_place_id,
                "source": source,
                "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "departures": rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def fetch_departures(
    stop_place_id: str = MOLDE_FERRY_STOP,
    n: int = 100,
    *,
    cache_path: str | Path = TIMETABLE_CACHE,
    force: bool = False,
) -> tuple[pd.DataFrame, str]:
    """Read cached departures first, then the Entur connector."""
    cache = Path(cache_path)
    if not force:
        cached = _read_cache(cache, stop_place_id)
        if cached is not None:
            return cached, "cache"
    df, source = live.entur_departures(stop_place_id, n)
    if len(df):
        _write_cache(cache, stop_place_id, df, source)
    return df, source


def next_departure(
    stop_place_id: str,
    after: datetime | str,
    *,
    n: int = 100,
    line: str = FERRY_LINE,
    destination: str = FERRY_DESTINATION,
    cache_path: str | Path = TIMETABLE_CACHE,
    force: bool = False,
) -> dict[str, Any] | None:
    """Return the first ferry departure at or after ``after``."""
    after_utc = _as_utc(after)
    df, source = fetch_departures(stop_place_id, n, cache_path=cache_path, force=force)
    if df.empty:
        return None
    when = df["expected_utc"] if "expected_utc" in df else df.get("aimed_utc")
    if when is None:
        return None
    when = pd.to_datetime(when, utc=True, errors="coerce")
    aimed = pd.to_datetime(df.get("aimed_utc"), utc=True, errors="coerce") if "aimed_utc" in df else when
    when = when.fillna(aimed)
    mask = when.notna() & (when >= pd.Timestamp(after_utc))
    if "line" in df:
        line_mask = df["line"].astype(str).str.strip().eq(str(line))
        if line_mask.any():
            mask &= line_mask
    if "destination" in df:
        dest_mask = df["destination"].astype(str).str.contains(str(destination), case=False, na=False)
        if dest_mask.any():
            mask &= dest_mask
    candidates = df.loc[mask].copy()
    if candidates.empty:
        return None
    candidates["_when"] = when.loc[mask]
    candidates = candidates.sort_values("_when")
    row = candidates.iloc[0]
    departure = row["_when"].to_pydatetime()
    wait_s = max(0.0, (departure - after_utc).total_seconds())
    return {
        "status": "joined",
        "source": source,
        "stop_place_id": stop_place_id,
        "line": str(row.get("line") or ""),
        "destination": str(row.get("destination") or ""),
        "departure_utc": departure.isoformat(timespec="seconds"),
        "wait_s": round(wait_s, 1),
        "realtime": bool(row.get("realtime")) if "realtime" in row else False,
    }


def timetable_for_route(
    route: dict[str, Any],
    departure: datetime | str,
    *,
    stop_place_id: str = MOLDE_FERRY_STOP,
    cache_path: str | Path = TIMETABLE_CACHE,
    force: bool = False,
) -> dict[str, Any]:
    """Join the next departure to the quay arrival from the road leg."""
    dep = _as_utc(departure)
    arrival = dep + timedelta(seconds=float(route.get("drive_s") or 0.0))
    joined = next_departure(
        stop_place_id,
        arrival,
        cache_path=cache_path,
        force=force,
    )
    if joined is None:
        return {
            "status": "unavailable",
            "source": "none",
            "stop_place_id": stop_place_id,
            "quay_arrival_utc": arrival.isoformat(timespec="seconds"),
            "wait_s": None,
            "reason": "no Entur departure at or after quay arrival",
        }
    joined["quay_arrival_utc"] = arrival.isoformat(timespec="seconds")
    return joined
