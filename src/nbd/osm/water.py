"""Build a filled fjord mask from OSM natural=bay centerlines.

OSM maps the fjord as a named bay centerline, not as a water polygon. The mask
buffers those real centerlines by a fixed display width, clips the result to the
view box, and rejects a mask that covers a known land seed. The centerlines are
OSM geometry. The buffer width is a display assumption and is recorded in the
manifest.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

try:  # shapely is a small core dependency; keep a clear fallback for old envs
    from shapely.geometry import LineString, Point, box
    from shapely.ops import unary_union
except ImportError:  # pragma: no cover - exercised only without the extra
    LineString = Point = box = None  # type: ignore[assignment]
    unary_union = None  # type: ignore[assignment]

SEA_MASK_ID = "sea-mask"
SEA_MASK_NAME = "Fjord water mask"
SEA_BUFFER_DEG = 0.006  # about 670 m at 62.7 N; display assumption, not a survey


def _rings(geom: Any) -> list[list[list[float]]]:
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        polys = [geom]
    elif geom.geom_type == "MultiPolygon":
        polys = list(geom.geoms)
    else:
        return []
    out: list[list[list[float]]] = []
    for poly in polys:
        for ring in [poly.exterior] + list(poly.interiors):
            pts = [[round(float(x), 7), round(float(y), 7)] for x, y in ring.coords]
            if len(pts) >= 4:
                out.append(pts)
    return out


def build_fjord_mask(
    bays: Iterable[dict[str, Any]],
    view_bbox: tuple[float, float, float, float],
    *,
    seed_points: Iterable[tuple[float, float]] | None = None,
    land_points: Iterable[tuple[float, float]] | None = None,
    buffer_deg: float = SEA_BUFFER_DEG,
) -> list[dict[str, Any]]:
    """Return one buffered bay mask, or an empty list when the mask is unsafe."""
    if LineString is None or box is None or unary_union is None:
        return []
    w, s, e, n = view_bbox
    if not (w < e and s < n) or buffer_deg <= 0:
        return []
    frame = box(w, s, e, n)
    lines = []
    for item in bays:
        coords = item.get("coords") or []
        if len(coords) < 2:
            continue
        try:
            line = LineString([(float(p[0]), float(p[1])) for p in coords])
        except (TypeError, ValueError):
            continue
        if not line.is_empty:
            lines.append(line)
    if not lines:
        return []
    mask = unary_union([line.buffer(buffer_deg) for line in lines]).intersection(frame)
    if mask.is_empty:
        return []
    seeds = list(seed_points or [((w + e) / 2.0, (s + n) / 2.0)])
    if not any(mask.contains(Point(float(lon), float(lat))) for lon, lat in seeds):
        return []
    for lon, lat in land_points or []:
        if mask.contains(Point(float(lon), float(lat))):
            return []
    ratio = mask.area / frame.area if frame.area > 0 else 1.0
    if ratio <= 0.005 or ratio >= 0.60:
        return []
    rings = _rings(mask)
    if not rings:
        return []
    lat0 = (s + n) / 2.0
    area_km2 = mask.area * 111.32 * (111.32 * math.cos(math.radians(lat0)))
    return [
        {
            "id": SEA_MASK_ID,
            "name": SEA_MASK_NAME,
            "kind": "sea",
            "source": "OSM natural=bay centerlines, buffered",
            "buffer_deg": round(float(buffer_deg), 6),
            "rings": rings,
            "area_km2": round(float(area_km2), 3),
            "coverage_ratio": round(float(ratio), 4),
        }
    ]
