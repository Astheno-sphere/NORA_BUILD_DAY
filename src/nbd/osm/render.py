"""Deterministic SVG plates for the OSM twin slice.

Palette: oxblood #6B1E2E, gold #C9A227, charcoal #24242A, paper #F6F1E7,
Montserrat. Plates read the same graph, route and state files as the outputs.
No external images, scripts or web fonts are used.
"""

from __future__ import annotations

import html
import math
from typing import Any, Callable

from .graph import OSM_ATTRIBUTION, OSM_LICENCE, RoadGraph, haversine_m

PAPER = "#F6F1E7"
GOLD = "#C9A227"
OXBLOOD = "#6B1E2E"
CHARCOAL = "#24242A"
BG = "#151518"
PANEL = "#1D1D22"
MAP_BG = "#111418"
MUTED = "#A9A196"
GRID = "#2A2A31"
WATER_FILL = "#1B2D35"
WATER_STROKE = "#35515D"
COAST_STROKE = "#66838E"
ROAD_MAJOR = "#9D9182"
ROAD_MINOR = "#736C65"
ROAD_SERVICE = "#565259"

FONT = "Montserrat, 'Avenir Next', 'Helvetica Neue', Arial, sans-serif"
MONO = FONT

ROAD_TIERS = {
    "major": {"motorway", "trunk", "primary", "secondary"},
    "minor": {"tertiary", "unclassified", "residential", "living_street"},
    "service": {"service"},
}

PLACE_RANK = {
    "city": 1,
    "town": 1,
    "village": 2,
    "suburb": 2,
    "borough": 2,
    "neighbourhood": 3,
    "quarter": 3,
    "hamlet": 4,
    "locality": 5,
    "farm": 9,
    "isolated_dwelling": 8,
}

DEFAULT_WATER_LABELS = [
    {"text": "Moldefjorden", "lon": 7.155, "lat": 62.684, "rotate": -8, "size": 16},
    {"text": "Fannefjorden", "lon": 7.235, "lat": 62.727, "rotate": 63, "size": 11.5},
]


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _fmt_min(seconds: float, digits: int = 0) -> str:
    value = seconds / 60.0
    return f"{value:.{digits}f} min"


def _fmt_clock(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _path_d(coords: list[list[float]] | tuple[tuple[float, float], ...], proj: Callable[[float, float], tuple[float, float]], close: bool = False) -> str:
    if not coords:
        return ""
    pts = [proj(float(p[0]), float(p[1])) for p in coords]
    out = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    out.extend(f"L{x:.1f},{y:.1f}" for x, y in pts[1:])
    if close:
        out.append("Z")
    return "".join(out)


def _multi_path_d(lines: list[Any], proj: Callable[[float, float], tuple[float, float]], close: bool = False) -> str:
    parts = [_path_d(line, proj, close=close) for line in lines]
    return "".join(p for p in parts if p)


def _ellipsis(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class MapCanvas:
    """Project lon/lat into a map frame and build clipped SVG layers."""

    def __init__(self, bbox: tuple[float, float, float, float], x: float, y: float, w: float, h: float, *, padding: float = 16.0, clip_id: str = "map-clip") -> None:
        self.bbox = bbox
        self.x, self.y, self.w, self.h = x, y, w, h
        self.clip_id = clip_id
        west, south, east, north = bbox
        self.lon0 = (west + east) / 2.0
        self.lat0 = (south + north) / 2.0
        self.kx = math.cos(math.radians(self.lat0))
        inner_w = max(1.0, w - 2 * padding)
        inner_h = max(1.0, h - 2 * padding)
        span_x = max(1e-9, (east - west) * self.kx)
        span_y = max(1e-9, north - south)
        self.scale = min(inner_w / span_x, inner_h / span_y)
        self.cx = x + w / 2.0
        self.cy = y + h / 2.0

    def proj(self, lon: float, lat: float) -> tuple[float, float]:
        px = self.cx + (lon - self.lon0) * self.kx * self.scale
        py = self.cy - (lat - self.lat0) * self.scale
        return px, py

    def px_per_km(self) -> float:
        return self.scale / 111.32

    def clip_def(self) -> str:
        return (
            f'<clipPath id="{self.clip_id}"><rect x="{self.x:.1f}" y="{self.y:.1f}" '
            f'width="{self.w:.1f}" height="{self.h:.1f}" rx="14"/></clipPath>'
        )

    def graticule(self, *, opacity: float = 0.55, font_size: float = 9.0) -> str:
        west, south, east, north = self.bbox
        parts = [f'<g clip-path="url(#{self.clip_id})" aria-hidden="true">']
        lon_step = 0.05
        lon = math.ceil(west / lon_step) * lon_step
        while lon <= east + 1e-9:
            x, _ = self.proj(lon, self.lat0)
            parts.append(f'<line x1="{x:.1f}" y1="{self.y:.1f}" x2="{x:.1f}" y2="{self.y + self.h:.1f}" stroke="{GRID}" stroke-width="0.8" opacity="{opacity}"/>')
            lon += lon_step
        lat_step = 0.025
        lat = math.ceil(south / lat_step) * lat_step
        while lat <= north + 1e-9:
            _, y = self.proj(self.lon0, lat)
            parts.append(f'<line x1="{self.x:.1f}" y1="{y:.1f}" x2="{self.x + self.w:.1f}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.8" opacity="{opacity}"/>')
            lat += lat_step
        parts.append("</g>")
        return "".join(parts)

    def water_layers(self, water: list[dict[str, Any]], *, detail: str = "full") -> str:
        if not water:
            return ""
        paths = []
        for poly in water:
            rings = poly.get("rings") or []
            if not rings:
                continue
            d = _multi_path_d(rings, self.proj, close=True)
            if d:
                paths.append(d)
        if not paths:
            return ""
        combined = "".join(paths)
        stroke = WATER_STROKE if detail == "full" else "#2A3E47"
        sw = 0.9 if detail == "full" else 0.5
        return (
            f'<g clip-path="url(#{self.clip_id})">'
            f'<path d="{combined}" fill="{WATER_FILL}" fill-rule="evenodd" stroke="{stroke}" '
            f'stroke-width="{sw}" stroke-linejoin="round"/></g>'
        )

    def coast_layers(self, coastline: list[dict[str, Any]], *, detail: str = "full") -> str:
        if not coastline:
            return ""
        lines = [c.get("coords") or [] for c in coastline if c.get("coords")]
        d = _multi_path_d(lines, self.proj, close=False)
        if not d:
            return ""
        if detail == "full":
            return (
                f'<g clip-path="url(#{self.clip_id})" fill="none" stroke-linecap="round" stroke-linejoin="round">'
                f'<path d="{d}" stroke="#0E2229" stroke-width="4.0" opacity="0.65"/>'
                f'<path d="{d}" stroke="{COAST_STROKE}" stroke-width="1.05" opacity="0.78"/>'
                f'</g>'
            )
        return (
            f'<g clip-path="url(#{self.clip_id})" fill="none" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{d}" stroke="#3E5964" stroke-width="0.7" opacity="0.7"/></g>'
        )

    def road_layers(self, graph: RoadGraph, *, detail: str = "full") -> str:
        paths: dict[str, list[Any]] = {"major": [], "minor": [], "service": []}
        for edge in graph.edges:
            if edge.ferry:
                continue
            tier = "service"
            if edge.highway in ROAD_TIERS["major"]:
                tier = "major"
            elif edge.highway in ROAD_TIERS["minor"]:
                tier = "minor"
            paths[tier].append(edge.geometry)
        d_major = _multi_path_d(paths["major"], self.proj)
        d_minor = _multi_path_d(paths["minor"], self.proj)
        d_service = _multi_path_d(paths["service"], self.proj)
        if detail == "full":
            return (
                f'<g clip-path="url(#{self.clip_id})" fill="none" stroke-linecap="round" stroke-linejoin="round">'
                f'<path d="{d_service}" stroke="{ROAD_SERVICE}" stroke-width="0.55" opacity="0.55"/>'
                f'<path d="{d_minor}" stroke="{ROAD_MINOR}" stroke-width="1.0" opacity="0.62"/>'
                f'<path d="{d_major}" stroke="{ROAD_MAJOR}" stroke-width="1.8" opacity="0.64"/>'
                f'</g>'
            )
        return (
            f'<g clip-path="url(#{self.clip_id})" fill="none" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{d_major}{d_minor}" stroke="{ROAD_MINOR}" stroke-width="0.55" opacity="0.38"/>'
            f'</g>'
        )


def _route_paths(route: dict[str, Any], proj: Callable[[float, float], tuple[float, float]]) -> tuple[str, str]:
    road_lines = []
    ferry_lines = []
    for seg in route.get("segments") or []:
        if seg["phase"] == "ferry":
            ferry_lines.append(seg["coords"])
        else:
            road_lines.append(seg["coords"])
    return _multi_path_d(road_lines, proj), _multi_path_d(ferry_lines, proj)


def _route_prefix_geometry(route: dict[str, Any], progress_m: float) -> list[list[float]]:
    """Coordinates of the route up to a distance along graph edges."""
    target = max(0.0, float(progress_m))
    out: list[list[float]] = []
    acc = 0.0
    for seg in route.get("segments") or []:
        coords = seg.get("coords") or []
        if not coords:
            continue
        seg_len = float(seg.get("length_m") or 0.0)
        if not out:
            out.append([float(coords[0][0]), float(coords[0][1])])
        if target >= acc + seg_len:
            for pt in coords[1:]:
                if out[-1] != [float(pt[0]), float(pt[1])]:
                    out.append([float(pt[0]), float(pt[1])])
            acc += seg_len
            continue
        local = 0.0 if seg_len <= 0 else max(0.0, min(1.0, (target - acc) / seg_len))
        pts = [(float(p[0]), float(p[1])) for p in coords]
        # cumulative distance along the edge geometry
        lengths = [haversine_m(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        total = sum(lengths)
        if total <= 0:
            out.append([pts[0][0], pts[0][1]])
            break
        want = local * total
        run = 0.0
        for i, seg_d in enumerate(lengths):
            if want <= run + seg_d or i == len(lengths) - 1:
                f = 0.0 if seg_d <= 0 else max(0.0, min(1.0, (want - run) / seg_d))
                lon = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f
                lat = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f
                pt = [round(lon, 7), round(lat, 7)]
                if out[-1] != pt:
                    out.append(pt)
                break
            prev = [pts[i][0], pts[i][1]]
            if out[-1] != prev:
                out.append(prev)
            run += seg_d
        break
    return out


def _route_layer(route: dict[str, Any], proj: Callable[[float, float], tuple[float, float]]) -> str:
    road_d, ferry_d = _route_paths(route, proj)
    parts = ['<g clip-path="url(#map-clip)" fill="none" stroke-linecap="round" stroke-linejoin="round">']
    if road_d:
        parts.append(f'<path d="{road_d}" stroke="{OXBLOOD}" stroke-width="9" opacity="0.95"/>')
        parts.append(f'<path d="{road_d}" stroke="{GOLD}" stroke-width="3.4"/>')
        parts.append(f'<path d="{road_d}" stroke="{PAPER}" stroke-width="0.9" opacity="0.32"/>')
    if ferry_d:
        parts.append(f'<path d="{ferry_d}" stroke="{OXBLOOD}" stroke-width="9" stroke-dasharray="13 10" opacity="0.95"/>')
        parts.append(f'<path d="{ferry_d}" stroke="{GOLD}" stroke-width="3.4" stroke-dasharray="13 10"/>')
        parts.append(f'<path d="{ferry_d}" stroke="{PAPER}" stroke-width="0.9" stroke-dasharray="13 10" opacity="0.35"/>')
    parts.append("</g>")
    return "".join(parts)


def _start_end_markers(route: dict[str, Any], proj: Callable[[float, float], tuple[float, float]]) -> str:
    start = route["from"]
    end = route["to"]
    sx, sy = proj(start["lon"], start["lat"])
    ex, ey = proj(end["lon"], end["lat"])
    parts = ['<g clip-path="url(#map-clip)">']
    # Start: paper core, oxblood ring.
    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="18" fill="{GOLD}" opacity="0.14"/>')
    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="10.5" fill="{PAPER}" stroke="{OXBLOOD}" stroke-width="4"/>')
    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="3.4" fill="{CHARCOAL}"/>')
    # End: charcoal core, gold ring.
    parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="19" fill="{GOLD}" opacity="0.18"/>')
    parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="11.5" fill="{CHARCOAL}" stroke="{GOLD}" stroke-width="4"/>')
    parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4.2" fill="{GOLD}"/>')
    parts.append("</g>")
    return "".join(parts)


def _pill(x: float, y: float, text: str, *, fill: str, stroke: str, color: str, font_size: float = 11.0, pad_x: float = 10.0, pad_y: float = 6.0, weight: int = 600, spacing: float = 1.2, anchor: str = "start") -> tuple[str, tuple[float, float, float, float]]:
    width = len(text) * font_size * 0.61 + 2 * pad_x
    height = font_size * 1.15 + 2 * pad_y
    if anchor == "end":
        rx = x - width
    elif anchor == "middle":
        rx = x - width / 2
    else:
        rx = x
    ry = y
    svg = (
        f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{width:.1f}" height="{height:.1f}" rx="{height / 2:.1f}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
        f'<text x="{rx + width / 2:.1f}" y="{ry + height / 2 + font_size * 0.35:.1f}" text-anchor="middle" '
        f'font-family="{FONT}" font-size="{font_size}" font-weight="{weight}" letter-spacing="{spacing}" '
        f'fill="{color}">{_esc(text)}</text>'
    )
    return svg, (rx, ry, rx + width, ry + height)


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 4.0) -> bool:
    return not (a[2] + pad < b[0] or a[0] - pad > b[2] or a[3] + pad < b[1] or a[1] - pad > b[3])


def _place_labels(
    canvas: MapCanvas,
    places: list[dict[str, Any]],
    route: dict[str, Any],
    boxes: list[tuple[float, float, float, float]],
    *,
    exclude: set[str],
    max_labels: int,
) -> str:
    west, south, east, north = canvas.bbox
    chosen: list[tuple[int, str, float, float, dict[str, Any]]] = []
    seen: set[str] = set()
    for p in places:
        name = p.get("name") or ""
        if not name or name in exclude or name in seen:
            continue
        if not (west <= p["lon"] <= east and south <= p["lat"] <= north):
            continue
        rank = PLACE_RANK.get(p.get("place", ""), 7)
        if rank > 5:
            continue
        # Keep labels away from the route endpoints; they get their own pills.
        dm = haversine_m((p["lon"], p["lat"]), (route["from"]["lon"], route["from"]["lat"]))
        de = haversine_m((p["lon"], p["lat"]), (route["to"]["lon"], route["to"]["lat"]))
        if dm < 450 or de < 450:
            continue
        chosen.append((rank, name, p["lon"], p["lat"], p))
        seen.add(name)
    chosen.sort(key=lambda item: (item[0], item[1]))
    parts = []
    count = 0
    for _, name, lon, lat, p in chosen:
        if count >= max_labels:
            break
        x, y = canvas.proj(lon, lat)
        if not (canvas.x + 20 <= x <= canvas.x + canvas.w - 20 and canvas.y + 20 <= y <= canvas.y + canvas.h - 20):
            continue
        text = _ellipsis(name, 18)
        font_size = 10.5
        width = len(text) * font_size * 0.62 + 18
        box = (x + 10, y - 9, x + 10 + width, y + 9)
        if any(_rects_overlap(box, b) for b in boxes):
            continue
        boxes.append(box)
        parts.append(
            f'<g clip-path="url(#{canvas.clip_id})">'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.3" fill="{PAPER}" opacity="0.72"/>'
            f'<text x="{x + 8:.1f}" y="{y + 3.8:.1f}" font-family="{FONT}" font-size="{font_size}" '
            f'font-weight="500" letter-spacing="0.7" fill="#D5CEC2" opacity="0.9">{_esc(text)}</text>'
            f'</g>'
        )
        count += 1
    return "".join(parts)


def _water_labels(canvas: MapCanvas, labels: list[dict[str, Any]] | None = None) -> str:
    parts = []
    for label in labels or DEFAULT_WATER_LABELS:
        lon, lat = float(label["lon"]), float(label["lat"])
        west, south, east, north = canvas.bbox
        if not (west <= lon <= east and south <= lat <= north):
            continue
        x, y = canvas.proj(lon, lat)
        size = float(label.get("size", 14))
        rotate = float(label.get("rotate", 0))
        parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" transform="rotate({rotate:.1f} {x:.1f} {y:.1f})" '
            f'text-anchor="middle" font-family="{FONT}" font-size="{size}" font-weight="500" '
            f'font-style="italic" letter-spacing="3.4" fill="#89A8B2" opacity="0.62">{_esc(label["text"])}</text>'
        )
    return "".join(parts)


def _endpoint_labels(canvas: MapCanvas, route: dict[str, Any], boxes: list[tuple[float, float, float, float]]) -> str:
    start = route["from"]
    end = route["to"]
    sx, sy = canvas.proj(start["lon"], start["lat"])
    ex, ey = canvas.proj(end["lon"], end["lat"])
    sx_box = canvas.x + 18 <= sx <= canvas.x + canvas.w - 18
    ex_box = canvas.x + 18 <= ex <= canvas.x + canvas.w - 18
    parts = []
    if sx_box:
        label = (start.get("label") or "Start").upper()
        gx = sx + 22 if sx < canvas.x + canvas.w - 180 else sx - 22
        gy = sy - 46 if sy > canvas.y + 64 else sy + 24
        svg, box = _pill(gx, gy, label, fill=CHARCOAL, stroke=OXBLOOD, color=PAPER, font_size=12, pad_x=12, pad_y=8, spacing=1.6, anchor="start" if sx < canvas.x + canvas.w - 180 else "end")
        boxes.append(box)
        parts.append(f'<g clip-path="url(#{canvas.clip_id})">{svg}</g>')
    if ex_box:
        label = (end.get("label") or "End").upper()
        gx = ex + 22 if ex < canvas.x + canvas.w - 180 else ex - 22
        gy = ey + 16 if ey < canvas.y + canvas.h - 78 else ey - 54
        svg, box = _pill(gx, gy, label, fill=CHARCOAL, stroke=GOLD, color=GOLD, font_size=12, pad_x=12, pad_y=8, spacing=1.6, anchor="start" if ex < canvas.x + canvas.w - 180 else "end")
        boxes.append(box)
        parts.append(f'<g clip-path="url(#{canvas.clip_id})">{svg}</g>')
    return "".join(parts)


def _scale_bar(canvas: MapCanvas) -> str:
    px_km = canvas.px_per_km()
    choices = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0]
    km = min(choices, key=lambda c: abs(c * px_km - 130))
    if km * px_km > 190:
        km = 1.0
    length = km * px_km
    x0 = canvas.x + 26
    y0 = canvas.y + canvas.h - 66
    label = f"{km:g} km"
    return (
        f'<g clip-path="url(#{canvas.clip_id})" font-family="{FONT}">'
        f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x0 + length:.1f}" y2="{y0:.1f}" stroke="{PAPER}" stroke-width="1.6"/>'
        f'<line x1="{x0:.1f}" y1="{y0 - 5:.1f}" x2="{x0:.1f}" y2="{y0 + 5:.1f}" stroke="{PAPER}" stroke-width="1.2"/>'
        f'<line x1="{x0 + length / 2:.1f}" y1="{y0 - 4:.1f}" x2="{x0 + length / 2:.1f}" y2="{y0 + 4:.1f}" stroke="{PAPER}" stroke-width="1"/>'
        f'<line x1="{x0 + length:.1f}" y1="{y0 - 5:.1f}" x2="{x0 + length:.1f}" y2="{y0 + 5:.1f}" stroke="{PAPER}" stroke-width="1.2"/>'
        f'<text x="{x0:.1f}" y="{y0 - 11:.1f}" font-size="10" letter-spacing="1.2" fill="{PAPER}" opacity="0.85">{label}</text>'
        f'</g>'
    )


def _north_arrow(canvas: MapCanvas) -> str:
    x = canvas.x + canvas.w - 42
    y = canvas.y + 38
    return (
        f'<g clip-path="url(#{canvas.clip_id})">'
        f'<path d="M{x:.1f},{y - 16:.1f} L{x + 6:.1f},{y + 8:.1f} L{x:.1f},{y + 3:.1f} L{x - 6:.1f},{y + 8:.1f} Z" fill="{GOLD}"/>'
        f'<text x="{x:.1f}" y="{y + 22:.1f}" text-anchor="middle" font-family="{FONT}" font-size="9.5" '
        f'font-weight="600" letter-spacing="1.4" fill="{PAPER}" opacity="0.85">N</text>'
        f'</g>'
    )


def _attribution_chip(canvas: MapCanvas, timestamp: str | None) -> str:
    text = f"{OSM_ATTRIBUTION} · {OSM_LICENCE}"
    x = canvas.x + 26
    y = canvas.y + canvas.h - 30
    width = len(text) * 6.2 + 24
    parts = [
        f'<g clip-path="url(#{canvas.clip_id})">',
        f'<rect x="{x:.1f}" y="{y - 13:.1f}" width="{width:.1f}" height="24" rx="12" fill="#0E1114" opacity="0.82" stroke="#343B40" stroke-width="0.8"/>',
        f'<text x="{x + 12:.1f}" y="{y + 3:.1f}" font-family="{FONT}" font-size="9.5" letter-spacing="0.3" fill="{PAPER}" opacity="0.84">{_esc(text)}</text>',
        "</g>",
    ]
    if timestamp:
        parts.append(
            f'<g clip-path="url(#{canvas.clip_id})"><text x="{canvas.x + canvas.w - 26:.1f}" y="{canvas.y + canvas.h - 20:.1f}" '
            f'text-anchor="end" font-family="{MONO}" font-size="9" letter-spacing="0.2" fill="{PAPER}" opacity="0.55">OSM {_esc(timestamp)}</text></g>'
        )
    return "".join(parts)


def _card(x: float, y: float, w: float, h: float, *, fill: str = PANEL, stroke: str = "#34343C") -> str:
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="16" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'


def _eyebrow(x: float, y: float, text: str) -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="10.5" font-weight="600" letter-spacing="2.3" fill="{GOLD}">{_esc(text)}</text>'


def _text(x: float, y: float, text: str, *, size: float = 13.0, fill: str = PAPER, weight: int = 500, anchor: str = "start", spacing: float = 0.0, opacity: float = 1.0, mono: bool = False) -> str:
    family = MONO if mono else FONT
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" letter-spacing="{spacing}" fill="{fill}" opacity="{opacity:g}">{_esc(text)}</text>'
    )


def _header(timestamp: str, data_level: str, *, eyebrow: str, title: str, subtitle: str,
            source: str = "OpenStreetMap via Overpass API") -> str:
    parts = [
        f'<rect x="0" y="0" width="1600" height="1080" fill="{BG}"/>',
        '<rect x="0" y="0" width="1600" height="5" fill="#6B1E2E"/>',
        f'<rect x="0" y="5" width="1600" height="2" fill="#C9A227" opacity="0.7"/>',
        _eyebrow(56, 62, eyebrow),
        _text(56, 112, title, size=44, weight=600, spacing=-0.6),
        _text(56, 138, subtitle, size=13.5, fill=MUTED, weight=400),
    ]
    badge_text = f"REAL OSM · {(data_level or 'cache').upper()}"
    badge_svg, _ = _pill(1544, 52, badge_text, fill="#101316", stroke=GOLD, color=GOLD, font_size=10.5, pad_x=13, pad_y=8, spacing=1.6, anchor="end")
    parts.append(badge_svg)
    parts.append(_text(1544, 102, f"OSM snapshot {timestamp}", size=11.5, fill=PAPER, weight=500, anchor="end", spacing=0.3, opacity=0.86))
    parts.append(_text(1544, 122, f"source: {source} · ODbL 1.0", size=10.5, fill=MUTED, weight=400, anchor="end", opacity=0.85))
    return "".join(parts)


def _footer(timestamp: str, hash_value: str) -> str:
    parts = [
        f'<line x1="56" y1="982" x2="1544" y2="982" stroke="#34343C" stroke-width="1"/>',
        _text(56, 1008, f"Geometry and tags: {OSM_ATTRIBUTION} · {OSM_LICENCE} · OSM snapshot {timestamp}", size=11, fill=MUTED, weight=400),
        _text(56, 1028, "NORA Build Day · OSM digital twin slice 01 · Molde, Møre og Romsdal", size=10.5, fill=MUTED, weight=400, opacity=0.85),
        _text(1544, 1008, "Scenario estimate from cached OSM graph. Not a measured trip.", size=11, fill=PAPER, weight=500, anchor="end", opacity=0.9),
        _text(1544, 1028, f"graph sha256 {hash_value[:16]}…", size=10.5, fill=GOLD, weight=500, anchor="end", spacing=0.5, opacity=0.9),
    ]
    return "".join(parts)


def render_route_plate(
    graph: RoadGraph,
    route: dict[str, Any],
    context: dict[str, Any],
) -> str:
    """Hero plate: map on the left, scenario and provenance on the right."""
    manifest = context.get("manifest") or graph.manifest or {}
    timestamp = str(manifest.get("source_timestamp_osm_base") or "unknown")
    view = tuple(manifest.get("view_bbox_wgs84") or context.get("view_bbox") or (7.02, 62.64, 7.26, 62.775))
    canvas = MapCanvas(view, 56, 148, 1000, 800, padding=22, clip_id="map-clip")
    start_label = route["from"].get("label") or "Start"
    end_label = route["to"].get("label") or "End"
    title = context.get("title") or f"{start_label} → {end_label}"
    subtitle = context.get("subtitle") or "Car route on real OSM graph · ferry leg on the OSM ferry way"
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1080" width="1600" height="1080" role="img" aria-labelledby="plate-title plate-desc">',
        f'<title id="plate-title">{_esc(title)} — NORA OSM digital twin slice</title>',
        f'<desc id="plate-desc">Route from {_esc(start_label)} to {_esc(end_label)} on OpenStreetMap graph edges with ferry geometry, water, coastline and provenance labels.</desc>',
        f'<defs>{canvas.clip_def()}<radialGradient id="map-vignette" cx="50%" cy="46%" r="74%"><stop offset="55%" stop-color="#0A0C0F" stop-opacity="0"/><stop offset="100%" stop-color="#07090B" stop-opacity="0.42"/></radialGradient></defs>',
        _header(timestamp, str(manifest.get("data_level") or "cache"), eyebrow="NORA // OSM DIGITAL TWIN // SLICE 01", title=title, subtitle=subtitle,
                source=str(manifest.get("source") or "OpenStreetMap via Overpass API")),
    ]
    # Map frame
    parts.append(f'<rect x="56" y="148" width="1000" height="800" rx="16" fill="{MAP_BG}" stroke="#34343C" stroke-width="1"/>')
    parts.append(canvas.graticule(opacity=0.5))
    parts.append(canvas.water_layers(context.get("water") or []))
    parts.append(canvas.coast_layers(context.get("coastline") or []))
    parts.append(_water_labels(canvas, context.get("water_labels")))
    parts.append(canvas.road_layers(graph))
    parts.append(_route_layer(route, canvas.proj))
    # small ferry label on the water route midpoint
    ferry_segs = [s for s in route.get("segments") or [] if s["phase"] == "ferry"]
    if ferry_segs:
        mid = ferry_segs[len(ferry_segs) // 2]["coords"][len(ferry_segs[len(ferry_segs) // 2]["coords"]) // 2]
        fx, fy = canvas.proj(mid[0], mid[1])
        label = "FERRY · OSM WAY"
        pill, _ = _pill(fx + 16, fy - 34, label, fill="#13171A", stroke=GOLD, color=GOLD, font_size=9.5, pad_x=10, pad_y=6, spacing=1.5)
        parts.append(f'<g clip-path="url(#{canvas.clip_id})"><line x1="{fx:.1f}" y1="{fy:.1f}" x2="{fx + 14:.1f}" y2="{fy - 17:.1f}" stroke="{GOLD}" stroke-width="0.8" opacity="0.7"/>{pill}</g>')
    boxes: list[tuple[float, float, float, float]] = [
        (canvas.x + 16, canvas.y + 14, canvas.x + 400, canvas.y + 70),
        (56, 0, 1600, 148),
        (1084, 0, 1544, 1080),
    ]
    parts.append(_place_labels(canvas, context.get("places") or [], route, boxes, exclude={start_label, end_label}, max_labels=7))
    parts.append(_start_end_markers(route, canvas.proj))
    parts.append(_endpoint_labels(canvas, route, boxes))
    parts.append(_scale_bar(canvas))
    parts.append(_north_arrow(canvas))
    parts.append(f'<rect x="56" y="148" width="1000" height="800" rx="16" fill="url(#map-vignette)" pointer-events="none"/>')
    parts.append(f'<rect x="56" y="148" width="1000" height="800" rx="16" fill="none" stroke="#4A4640" stroke-width="1.2"/>')
    parts.append(_attribution_chip(canvas, timestamp))

    # Sidebar cards
    sx, sw = 1084.0, 460.0
    # Card 1: metrics
    parts.append(_card(sx, 148, sw, 228))
    parts.append(_eyebrow(sx + 24, 178, "ROUTE / SCENARIO ESTIMATE"))
    parts.append(_text(sx + 24, 240, f"{route['distance_m'] / 1000:.1f} km", size=44, weight=600, spacing=-1.0))
    parts.append(_text(sx + 24, 262, f"{route['road_m'] / 1000:.1f} km road + {route['ferry_m'] / 1000:.1f} km ferry", size=11.5, fill=MUTED, weight=400))
    parts.append(_text(sx + sw - 24, 240, _fmt_min(route["total_s"]), size=38, weight=600, fill=GOLD, anchor="end", spacing=-0.8))
    parts.append(_text(sx + sw - 24, 262, "total including wait", size=11.5, fill=MUTED, weight=400, anchor="end"))
    # time split bar
    bar_x, bar_y, bar_w, bar_h = sx + 24, 288, sw - 48, 9
    drive_s = float(route["drive_s"])
    wait_s = float(route["ferry_wait_s"])
    ferry_s = float(route["ferry_s"])
    total = max(1e-9, drive_s + wait_s + ferry_s)
    w_drive = bar_w * drive_s / total
    w_wait = bar_w * wait_s / total
    w_ferry = bar_w * ferry_s / total
    parts.append(f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4.5" fill="#101216"/>')
    if w_drive > 0:
        parts.append(f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{max(2, w_drive):.1f}" height="{bar_h:.1f}" rx="4.5" fill="{GOLD}"/>')
    if w_wait > 0:
        parts.append(f'<rect x="{bar_x + w_drive:.1f}" y="{bar_y:.1f}" width="{w_wait:.1f}" height="{bar_h:.1f}" fill="{OXBLOOD}"/>')
    if w_ferry > 0:
        parts.append(f'<rect x="{bar_x + w_drive + w_wait:.1f}" y="{bar_y:.1f}" width="{w_ferry:.1f}" height="{bar_h:.1f}" rx="4.5" fill="{GOLD}" opacity="0.62"/>')
    labels = [
        ("DRIVE", _fmt_min(drive_s, 1), GOLD),
        ("WAIT", _fmt_min(wait_s, 1), "#C98A95"),
        ("FERRY", _fmt_min(ferry_s, 1), PAPER),
    ]
    col_x = [bar_x, bar_x + bar_w * 0.36, bar_x + bar_w * 0.68]
    for (lab, val, color), x in zip(labels, col_x):
        parts.append(_text(x, 326, lab, size=9.5, fill=MUTED, weight=600, spacing=1.5))
        parts.append(_text(x, 347, val, size=13.5, fill=color, weight=600))

    # Card 2: graph provenance
    cy = 390
    parts.append(_card(sx, cy, sw, 196))
    parts.append(_eyebrow(sx + 24, cy + 30, "GRAPH PROVENANCE"))
    parts.append(_text(sx + 24, cy + 66, f"{manifest.get('edges', 0):,} edges", size=20, weight=600))
    parts.append(_text(sx + 24, cy + 87, f"{manifest.get('nodes', 0):,} nodes · {manifest.get('ferry_edges', 0)} ferry edges", size=11, fill=MUTED))
    parts.append(_text(sx + sw - 24, cy + 66, "maxspeed source", size=10, fill=MUTED, anchor="end", spacing=0.5))
    src = manifest.get("maxspeed_sources") or {}
    parts.append(_text(sx + sw - 24, cy + 87, f"{src.get('osm_tag', 0):,} tagged · {src.get('class_default', 0):,} default", size=11, fill=PAPER, anchor="end"))
    parts.append(f'<line x1="{sx + 24:.1f}" y1="{cy + 106:.1f}" x2="{sx + sw - 24:.1f}" y2="{cy + 106:.1f}" stroke="#34343C" stroke-width="1"/>')
    parts.append(_text(sx + 24, cy + 132, str(manifest.get("source") or "OpenStreetMap via Overpass API"), size=11.5, weight=500))
    parts.append(_text(sx + 24, cy + 151, f"snapshot {timestamp} · {manifest.get('licence', OSM_LICENCE)}", size=10.5, fill=MUTED))
    parts.append(_text(sx + 24, cy + 174, f"graph sha256 {str(manifest.get('graph_hash', ''))[:24]}…", size=10.5, fill=GOLD, mono=True))

    # Card 3: assumptions
    cy = 600
    parts.append(_card(sx, cy, sw, 192))
    parts.append(_eyebrow(sx + 24, cy + 30, "MODEL ASSUMPTIONS / LABELLED"))
    timetable = route.get("timetable") or {}
    if timetable.get("status") == "joined":
        wait_line = (f"Ferry wait {_fmt_min(route.get('ferry_wait_s', 0.0), 0)} = next Entur departure "
                     f"{str(timetable.get('departure_utc', ''))[11:16]}")
        departure_line = f"Entur timetable joined ({timetable.get('source', 'cache')}); departure is scenario input"
    else:
        wait_line = f"Ferry wait {_fmt_min(route.get('ferry_wait_s', 0.0), 0)} = OSM interval / 2"
        departure_line = "Timetable unavailable; departure is a scenario input"
    assumptions = [
        f"Winter speed factor {route.get('speed_factor', 1.0):.2f} on road edges",
        wait_line,
        "Untagged maxspeed falls back to road-class default",
        "Route follows graph edge geometry, including ferry way",
        departure_line,
    ]
    for i, line in enumerate(assumptions):
        yy = cy + 58 + i * 24
        parts.append(f'<circle cx="{sx + 29:.1f}" cy="{yy - 4:.1f}" r="2.2" fill="{GOLD}"/>')
        parts.append(_text(sx + 40, yy, line, size=11.2, fill=PAPER if i < 2 else MUTED, weight=500 if i < 2 else 400))

    # Card 4: legend
    cy = 806
    parts.append(_card(sx, cy, sw, 142))
    parts.append(_eyebrow(sx + 24, cy + 30, "LEGEND & BOUNDARY"))
    parts.append(f'<line x1="{sx + 24:.1f}" y1="{cy + 53:.1f}" x2="{sx + 70:.1f}" y2="{cy + 53:.1f}" stroke="{GOLD}" stroke-width="3.2" stroke-linecap="round"/><line x1="{sx + 24:.1f}" y1="{cy + 53:.1f}" x2="{sx + 70:.1f}" y2="{cy + 53:.1f}" stroke="{OXBLOOD}" stroke-width="7" stroke-linecap="round" opacity="0.5"/>')
    parts.append(_text(sx + 82, cy + 57, "Route on graph edges", size=11, fill=PAPER))
    parts.append(f'<line x1="{sx + 236:.1f}" y1="{cy + 53:.1f}" x2="{sx + 282:.1f}" y2="{cy + 53:.1f}" stroke="{GOLD}" stroke-width="3.0" stroke-dasharray="7 6" stroke-linecap="round"/>')
    parts.append(_text(sx + 294, cy + 57, "OSM ferry way", size=11, fill=PAPER))
    parts.append(f'<line x1="{sx + 24:.1f}" y1="{cy + 79:.1f}" x2="{sx + 70:.1f}" y2="{cy + 79:.1f}" stroke="{COAST_STROKE}" stroke-width="1.4"/>')
    parts.append(_text(sx + 82, cy + 83, "OSM coastline / sea mask", size=11, fill=PAPER))
    parts.append(_text(sx + 24, cy + 117, "Real OSM geometry and tags. Synthetic only:", size=10.5, fill=MUTED))
    parts.append(_text(sx + 24, cy + 133, "speed fallback, winter factor, ferry wait model.", size=10.5, fill=MUTED))

    parts.append(_footer(timestamp, str(manifest.get("graph_hash", ""))))
    parts.append("</svg>")
    return "".join(parts)


def _snapshot_panel(
    canvas: MapCanvas,
    graph: RoadGraph,
    route: dict[str, Any],
    state: dict[str, Any],
    *,
    title: str,
    panel_x: float,
    panel_y: float,
    panel_w: float,
    panel_h: float,
    context: dict[str, Any],
) -> str:
    parts = [
        f'<g>',
        f'<rect x="{panel_x:.1f}" y="{panel_y:.1f}" width="{panel_w:.1f}" height="{panel_h:.1f}" rx="14" fill="{MAP_BG}" stroke="#34343C" stroke-width="1"/>',
        canvas.graticule(opacity=0.35),
        canvas.water_layers(context.get("water") or [], detail="mini"),
        canvas.coast_layers(context.get("coastline") or [], detail="mini"),
        canvas.road_layers(graph, detail="mini"),
    ]
    # Full route faint, completed part bright.
    road_d, ferry_d = _route_paths(route, canvas.proj)
    parts.append(f'<g clip-path="url(#{canvas.clip_id})" fill="none" stroke-linecap="round" stroke-linejoin="round">')
    if road_d:
        parts.append(f'<path d="{road_d}" stroke="{GOLD}" stroke-width="1.3" opacity="0.38"/>')
    if ferry_d:
        parts.append(f'<path d="{ferry_d}" stroke="{GOLD}" stroke-width="1.3" stroke-dasharray="5 5" opacity="0.38"/>')
    prefix = _route_prefix_geometry(route, float(state["progress_m"]))
    d_pref = _path_d(prefix, canvas.proj)
    if d_pref:
        parts.append(f'<path d="{d_pref}" stroke="{OXBLOOD}" stroke-width="5.0" opacity="0.9"/>')
        parts.append(f'<path d="{d_pref}" stroke="{GOLD}" stroke-width="2.2"/>')
    parts.append('</g>')
    # start / end dots
    sx, sy = canvas.proj(route["from"]["lon"], route["from"]["lat"])
    ex, ey = canvas.proj(route["to"]["lon"], route["to"]["lat"])
    parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="5" fill="{CHARCOAL}" stroke="{GOLD}" stroke-width="1.8"/>')
    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.5" fill="{PAPER}" stroke="{OXBLOOD}" stroke-width="1.8"/>')
    # current marker
    mx, my = canvas.proj(float(state["lon"]), float(state["lat"]))
    parts.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="15" fill="{GOLD}" opacity="0.17"/>')
    parts.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="8.5" fill="{PAPER}" stroke="{OXBLOOD}" stroke-width="3"/>')
    parts.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="3" fill="{CHARCOAL}"/>')
    # top chip
    elapsed = float(state["elapsed_s"])
    chip_text = f"T+{_fmt_clock(elapsed)}"
    chip, _ = _pill(panel_x + 14, panel_y + 14, chip_text, fill="#0E1114", stroke=OXBLOOD, color=PAPER, font_size=10.5, pad_x=11, pad_y=7, spacing=1.4)
    parts.append(chip)
    # phase label top right
    phase = str(state["phase"])
    phase_label = {
        "road": "ROAD · GRAPH EDGE",
        "ferry": "FERRY · OSM WAY",
        "ferry_wait": "WAIT · QUAY",
    }.get(phase, phase.upper())
    phase_color = GOLD if phase != "ferry_wait" else "#D79AA5"
    parts.append(_text(panel_x + panel_w - 14, panel_y + 30, phase_label, size=9.5, fill=phase_color, weight=600, anchor="end", spacing=1.4))
    # bottom gradient strip and text
    parts.append(f'<rect x="{panel_x + 1:.1f}" y="{panel_y + panel_h - 72:.1f}" width="{panel_w - 2:.1f}" height="71" rx="13" fill="#0D1013" opacity="0.86"/>')
    parts.append(_text(panel_x + 18, panel_y + panel_h - 43, title, size=15, weight=600, fill=PAPER, spacing=-0.2))
    timestamp = str(state.get("timestamp", ""))
    clock = timestamp[11:16] if len(timestamp) >= 16 else ""
    detail = f"{clock} · {phase.replace('_', ' ')} · {float(state['speed_kmh']):.1f} km/h"
    parts.append(_text(panel_x + 18, panel_y + panel_h - 22, detail, size=10.5, fill=MUTED, weight=400, spacing=0.3))
    parts.append(f'<rect x="{panel_x:.1f}" y="{panel_y:.1f}" width="{panel_w:.1f}" height="{panel_h:.1f}" rx="14" fill="none" stroke="#45423D" stroke-width="1"/>')
    parts.append("</g>")
    return "".join(parts)


def render_transient_plate(
    graph: RoadGraph,
    route: dict[str, Any],
    states: Any,
    snapshots: list[tuple[str, dict[str, Any]]],
    context: dict[str, Any],
) -> str:
    """Transient plate: four state snapshots plus trajectory provenance."""
    manifest = context.get("manifest") or graph.manifest or {}
    timestamp = str(manifest.get("source_timestamp_osm_base") or "unknown")
    view = tuple(manifest.get("view_bbox_wgs84") or context.get("view_bbox") or (7.02, 62.64, 7.26, 62.775))
    start_label = route["from"].get("label") or "Start"
    end_label = route["to"].get("label") or "End"
    title = f"{start_label} → {end_label} / one departure, four states"
    departure = context.get("departure") or "2026-12-16T08:00:00+01:00"
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1080" width="1600" height="1080" role="img" aria-labelledby="plate-title plate-desc">',
        f'<title id="plate-title">{_esc(title)} — NORA OSM digital twin transient state</title>',
        f'<desc id="plate-desc">Four time snapshots of a route from {_esc(start_label)} to {_esc(end_label)} on real OpenStreetMap graph edges, with a labelled ferry wait assumption and ODbL attribution.</desc>',
        f'<defs><radialGradient id="map-vignette" cx="50%" cy="46%" r="74%"><stop offset="55%" stop-color="#0A0C0F" stop-opacity="0"/><stop offset="100%" stop-color="#07090B" stop-opacity="0.36"/></radialGradient></defs>',
        _header(timestamp, str(manifest.get("data_level") or "cache"), eyebrow="NORA // OSM DIGITAL TWIN // TRANSIENT STATE", title=title, subtitle="Time-indexed positions along stored edge geometry · 30 s state step",
                source=str(manifest.get("source") or "OpenStreetMap via Overpass API")),
    ]
    # 2x2 panels
    positions = [(56, 148), (586, 148), (56, 548), (586, 548)]
    panel_w, panel_h = 514, 382
    for i, (panel_x, panel_y) in enumerate(positions[: len(snapshots)]):
        snap_title, state = snapshots[i]
        canvas = MapCanvas(view, panel_x, panel_y, panel_w, panel_h, padding=14, clip_id=f"mini-clip-{i}")
        # clip definition local to this group
        parts.append(f'<defs>{canvas.clip_def()}</defs>')
        parts.append(
            _snapshot_panel(
                canvas,
                graph,
                route,
                state,
                title=snap_title,
                panel_x=panel_x,
                panel_y=panel_y,
                panel_w=panel_w,
                panel_h=panel_h,
                context=context,
            )
        )
    # Sidebar
    sx, sw = 1124.0, 420.0
    parts.append(_card(sx, 148, sw, 228))
    parts.append(_eyebrow(sx + 22, 178, "TRANSIENT SUMMARY"))
    parts.append(_text(sx + 22, 238, _fmt_min(route["total_s"]), size=42, weight=600, fill=GOLD, spacing=-0.8))
    parts.append(_text(sx + 22, 262, f"{route['distance_m'] / 1000:.1f} km · scenario departure", size=11.5, fill=MUTED))
    parts.append(_text(sx + sw - 22, 238, str(departure)[11:16] if len(str(departure)) >= 16 else "", size=26, weight=500, anchor="end"))
    parts.append(_text(sx + sw - 22, 262, "local clock", size=10, fill=MUTED, anchor="end"))
    # phase bar
    bar_x, bar_y, bar_w, bar_h = sx + 22, 286, sw - 44, 10
    total = max(1e-9, float(route["drive_s"]) + float(route["ferry_wait_s"]) + float(route["ferry_s"]))
    w1 = bar_w * float(route["drive_s"]) / total
    w2 = bar_w * float(route["ferry_wait_s"]) / total
    w3 = bar_w * float(route["ferry_s"]) / total
    parts.append(f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="5" fill="#101216"/>')
    parts.append(f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{max(2, w1):.1f}" height="{bar_h:.1f}" rx="5" fill="{GOLD}"/>')
    parts.append(f'<rect x="{bar_x + w1:.1f}" y="{bar_y:.1f}" width="{max(2, w2):.1f}" height="{bar_h:.1f}" fill="{OXBLOOD}"/>')
    parts.append(f'<rect x="{bar_x + w1 + w2:.1f}" y="{bar_y:.1f}" width="{max(2, w3):.1f}" height="{bar_h:.1f}" rx="5" fill="{GOLD}" opacity="0.6"/>')
    items = [
        ("Drive", route["drive_s"], GOLD),
        ("Ferry wait", route["ferry_wait_s"], "#D79AA5"),
        ("Ferry", route["ferry_s"], PAPER),
    ]
    for i, (lab, sec, color) in enumerate(items):
        yy = 326 + i * 17
        parts.append(f'<rect x="{sx + 22:.1f}" y="{yy - 8:.1f}" width="10" height="6" rx="3" fill="{color}"/>')
        parts.append(_text(sx + 40, yy, lab, size=10.5, fill=MUTED))
        parts.append(_text(sx + sw - 22, yy, _fmt_min(sec, 1), size=10.5, fill=PAPER, anchor="end", weight=500))

    # Timeline card
    cy = 390
    parts.append(_card(sx, cy, sw, 330))
    parts.append(_eyebrow(sx + 22, cy + 30, "STATE TIMELINE"))
    line_x = sx + 44
    top_y, bottom_y = cy + 62, cy + 282
    parts.append(f'<line x1="{line_x:.1f}" y1="{top_y:.1f}" x2="{line_x:.1f}" y2="{bottom_y:.1f}" stroke="#34343C" stroke-width="2"/>')
    # color the timeline by phase
    for i, (snap_title, state) in enumerate(snapshots[:4]):
        frac = float(state["elapsed_s"]) / max(1e-9, float(route["total_s"]))
        yy = top_y + (bottom_y - top_y) * frac
        phase = str(state["phase"])
        color = "#D79AA5" if phase == "ferry_wait" else GOLD
        parts.append(f'<circle cx="{line_x:.1f}" cy="{yy:.1f}" r="6" fill="{BG}" stroke="{color}" stroke-width="2.5"/>')
        parts.append(_text(sx + 62, yy - 2, snap_title, size=11.5, weight=600, fill=PAPER))
        detail = f"T+{_fmt_clock(float(state['elapsed_s']))} · {phase.replace('_', ' ')} · {float(state['speed_kmh']):.1f} km/h"
        parts.append(_text(sx + 62, yy + 15, detail, size=9.8, fill=MUTED))

    # State file card
    cy = 734
    parts.append(_card(sx, cy, sw, 214))
    parts.append(_eyebrow(sx + 22, cy + 30, "STATE OUTPUT / REPRODUCIBLE"))
    parts.append(_text(sx + 22, cy + 62, f"{len(states):,} state rows", size=20, weight=600))
    parts.append(_text(sx + 22, cy + 83, "twin_state.parquet + twin_state.csv · dt 30 s", size=10.5, fill=MUTED))
    parts.append(f'<line x1="{sx + 22:.1f}" y1="{cy + 100:.1f}" x2="{sx + sw - 22:.1f}" y2="{cy + 100:.1f}" stroke="#34343C" stroke-width="1"/>')
    fields = "elapsed_s · timestamp · lat · lon · edge_id · phase · speed_kmh · progress_m"
    parts.append(_text(sx + 22, cy + 124, fields, size=9.2, fill=MUTED, mono=True))
    parts.append(_text(sx + 22, cy + 152, "Model boundary: scenario simulation on real OSM geometry.", size=10.5, fill=PAPER))
    timetable = route.get("timetable") or {}
    wait_note = ("Ferry wait = next Entur departure. Timetable joined."
                 if timetable.get("status") == "joined"
                 else "Ferry wait = OSM interval / 2. Timetable is not connected.")
    parts.append(_text(sx + 22, cy + 171, wait_note, size=10.5, fill=MUTED))
    parts.append(_text(sx + 22, cy + 190, f"OSM snapshot {timestamp} · ODbL 1.0", size=10, fill=GOLD))

    parts.append(_footer(timestamp, str(manifest.get("graph_hash", ""))))
    parts.append("</svg>")
    return "".join(parts)
