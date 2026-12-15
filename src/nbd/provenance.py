"""Per-input data provenance shared by solutions, the workflow runner and the brief.

Each workflow records where each input came from: ``live`` (this process fetched it),
``cache`` (read from the disk cache) or ``synthetic`` (seeded fallback). The overall
run level is ``mixed`` when real inputs sit next to fallback inputs, so a brief or
console never hides a live input behind the word "synthetic" or the reverse.
"""

from __future__ import annotations

from typing import Any, Iterable

LEVELS = ("live", "cache", "synthetic", "labelled")


def level_of(source: str | None) -> str:
    """Collapse a connector source string to one label."""
    text = str(source or "").strip().lower()
    if text in LEVELS:
        return text
    if "synthetic" in text:
        return "synthetic"
    if "cache" in text:
        return "cache"
    if "live" in text:
        return "live"
    return "labelled"


def data_input(key: str, label: str, level: str | None, source: str = "",
               rows: int = 0, note: str = "") -> dict[str, Any]:
    """One labelled input for a workflow run."""
    return {
        "key": str(key),
        "label": str(label),
        "level": level_of(level),
        "source": str(source),
        "rows": int(rows or 0),
        "note": str(note or ""),
    }


def input_label(inputs: Iterable[dict[str, Any]]) -> str:
    """Short legacy-style source string, e.g. ``pv:live prices:live load:synthetic``."""
    parts = [f"{item['key']}:{item['level']}" for item in inputs]
    return " ".join(parts) if parts else "labelled"


def real_input_count(inputs: Iterable[dict[str, Any]]) -> int:
    return sum(1 for item in inputs if item.get("level") in ("live", "cache"))


def overall_level(inputs: Iterable[dict[str, Any]], fallback: str = "") -> str:
    """Collapse per-input levels. Any real plus any fallback input is ``mixed``."""
    levels = [str(item.get("level") or "") for item in inputs]
    if not levels:
        return level_of(fallback)
    real = {level for level in levels if level in ("live", "cache")}
    if not real:
        return "synthetic" if "synthetic" in levels else level_of(fallback)
    if any(level not in ("live", "cache") for level in levels):
        return "mixed"
    return "cache" if "cache" in real else "live"


def parse_data_source(label: str) -> list[dict[str, Any]]:
    """Recover per-input labels from an older ``key:level`` data_source string."""
    out: list[dict[str, Any]] = []
    for token in str(label or "").split():
        if ":" not in token:
            continue
        key, level = token.split(":", 1)
        level = level.strip(",;")
        if level in ("live", "cache", "synthetic"):
            out.append({"key": key, "label": key, "level": level,
                        "source": "", "rows": 0, "note": ""})
    return out
