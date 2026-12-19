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
    """Accept exact connector labels. Substrings such as 'not live' are not proof."""
    text = str(source or "").strip().lower()
    return text if text in LEVELS else "labelled"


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
        return "synthetic" if "synthetic" in levels else "labelled"
    if any(level not in ("live", "cache") for level in levels):
        return "mixed"
    return "cache" if "cache" in real else "live"


def provenance_issues(label: str, inputs: list) -> list[str]:
    """Structural consistency check, not authentication of the data source.

    Accept an exact overall label or a full per-input label, never an arbitrary
    nonempty string; actual data claims still require independent evidence checks.
    """
    issues: list[str] = []
    if not isinstance(inputs, list) or not inputs:
        return ["no per-input provenance"]
    seen: set[str] = set()
    for item in inputs:
        if not isinstance(item, dict):
            issues.append("input entry is not an object")
            continue
        key = item.get("key")
        if not isinstance(key, str) or not key.strip() or key in seen:
            issues.append("missing or duplicate input key")
        else:
            seen.add(key)
        if item.get("level") not in LEVELS:
            issues.append(f"{key}: invalid provenance level")
        if not isinstance(item.get("source"), str) or not item["source"].strip():
            issues.append(f"{key}: missing input source")
        rows = item.get("rows")
        if type(rows) is not int or rows < 0:
            issues.append(f"{key}: invalid row count")
        elif item.get("level") in ("live", "cache") and not rows:
            issues.append(f"{key}: empty real input")
    if not issues and (not isinstance(label, str) or
                       label.strip() not in (input_label(inputs), overall_level(inputs))):
        issues.append("data_source contradicts or omits per-input labels")
    return issues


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
