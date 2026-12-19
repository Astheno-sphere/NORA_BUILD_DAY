"""Deterministic SVG scene renderer for the NORA visual engine.

The renderer reads only the validated Scene contract. It uses the project
palette, external-resource-free SVG and explicit provenance labels. No script,
web font, tile server or remote image is used.
"""
from __future__ import annotations

import html
import math
from typing import Any

from .scene import LineGeometry, PointGeometry, PolygonGeometry, Scene, SceneLayer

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
ROAD_CONTEXT = "#736C65"
PLACE_COLOR = "#C8C1B5"
FONT = "Montserrat, 'Avenir Next', 'Helvetica Neue', Arial, sans-serif"


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _fmt(value: float, digits: int = 1) -> str:
    return f"{float(value):.{digits}f}"


def _path_d(coords: tuple[tuple[float, float], ...], project) -> str:
    if not coords:
        return ""
    points = [project(lon, lat) for lon, lat in coords]
    parts = [f"M{points[0][0]:.1f},{points[0][1]:.1f}"]
    parts.extend(f"L{x:.1f},{y:.1f}" for x, y in points[1:])
    return "".join(parts)


class _Canvas:
    def __init__(self, bbox: tuple[float, float, float, float], x: float, y: float,
                 w: float, h: float, padding: float = 26.0, clip_id: str = "scene-map-clip") -> None:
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

    def project(self, lon: float, lat: float) -> tuple[float, float]:
        return (self.cx + (lon - self.lon0) * self.kx * self.scale,
                self.cy - (lat - self.lat0) * self.scale)

    def clip_def(self) -> str:
        return (f'<clipPath id="{self.clip_id}"><rect x="{self.x:.1f}" y="{self.y:.1f}" '
                f'width="{self.w:.1f}" height="{self.h:.1f}" rx="16"/></clipPath>')


def _pill(x: float, y: float, text: str, *, fill: str, stroke: str, color: str,
          anchor: str = "start", font_size: float = 10.5, pad_x: float = 10.0,
          pad_y: float = 6.0) -> tuple[str, float]:
    width = len(text) * font_size * 0.62 + 2 * pad_x
    height = font_size * 1.2 + 2 * pad_y
    left = x if anchor == "start" else x - width
    top = y
    svg = (f'<rect x="{left:.1f}" y="{top:.1f}" width="{width:.1f}" height="{height:.1f}" '
           f'rx="{height / 2:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
           f'<text x="{left + width / 2:.1f}" y="{top + height / 2 + font_size * 0.35:.1f}" '
           f'text-anchor="middle" font-family="{FONT}" font-size="{font_size}" font-weight="600" '
           f'letter-spacing="1.1" fill="{color}">{_esc(text)}</text>')
    return svg, width


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _text(x: float, y: float, text: str, *, size: float = 12.0, fill: str = PAPER,
          weight: int = 500, anchor: str = "start", spacing: float = 0.0,
          opacity: float = 1.0, mono: bool = False) -> str:
    family = FONT if not mono else FONT
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}" letter-spacing="{spacing}" '
            f'fill="{fill}" opacity="{opacity:g}">{_esc(text)}</text>')


def _eyebrow(x: float, y: float, text: str) -> str:
    return _text(x, y, text, size=10.2, fill=GOLD, weight=600, spacing=2.0)


def _card(x: float, y: float, w: float, h: float) -> str:
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="14" '
            f'fill="{PANEL}" stroke="#34343C" stroke-width="1"/>')


def _layer_features(scene: Scene, style: str) -> list[LineGeometry | PointGeometry | PolygonGeometry]:
    return [feature for layer in scene.layers if layer.style == style for feature in layer.features]


def _draw_layer(layer: SceneLayer, canvas: _Canvas, parts: list[str]) -> None:
    style = layer.style
    if style == "water":
        for feature in layer.features:
            if not isinstance(feature, PolygonGeometry):
                continue
            d = "".join(_path_d(ring, canvas.project) + "Z" for ring in feature.rings)
            parts.append(f'<path d="{d}" fill="{WATER_FILL}" fill-rule="evenodd" '
                         f'stroke="{WATER_STROKE}" stroke-width="0.9" stroke-linejoin="round"/>')
        return
    if style == "coastline":
        d = "".join(_path_d(feature.coords, canvas.project) for feature in layer.features
                    if isinstance(feature, LineGeometry))
        parts.append(f'<path d="{d}" fill="none" stroke="{COAST_STROKE}" stroke-width="1.0" '
                     f'opacity="0.78" stroke-linecap="round" stroke-linejoin="round"/>')
        return
    if style == "context-road":
        d = "".join(_path_d(feature.coords, canvas.project) for feature in layer.features
                    if isinstance(feature, LineGeometry))
        parts.append(f'<path d="{d}" fill="none" stroke="{ROAD_CONTEXT}" stroke-width="0.8" '
                     f'opacity="0.55" stroke-linecap="round" stroke-linejoin="round"/>')
        return
    if style in ("route-road", "route-ferry"):
        d = "".join(_path_d(feature.coords, canvas.project) for feature in layer.features
                    if isinstance(feature, LineGeometry))
        dash = ' stroke-dasharray="12 9"' if style == "route-ferry" else ""
        parts.append(f'<path d="{d}" fill="none" stroke="{OXBLOOD}" stroke-width="8.5" '
                     f'opacity="0.95" stroke-linecap="round" stroke-linejoin="round"{dash}/>')
        parts.append(f'<path d="{d}" fill="none" stroke="{GOLD}" stroke-width="3.3" '
                     f'stroke-linecap="round" stroke-linejoin="round"{dash}/>')
        parts.append(f'<path d="{d}" fill="none" stroke="{PAPER}" stroke-width="0.8" '
                     f'opacity="0.30" stroke-linecap="round" stroke-linejoin="round"{dash}/>')
        return
    if style == "place":
        for feature in layer.features:
            if not isinstance(feature, PointGeometry):
                continue
            x, y = canvas.project(feature.lon, feature.lat)
            if not (canvas.x + 10 <= x <= canvas.x + canvas.w - 10 and
                    canvas.y + 10 <= y <= canvas.y + canvas.h - 10):
                continue
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.8" fill="{PLACE_COLOR}" opacity="0.72"/>')
        return
    if style in ("marker-start", "marker-end"):
        for feature in layer.features:
            if not isinstance(feature, PointGeometry):
                continue
            x, y = canvas.project(feature.lon, feature.lat)
            if style == "marker-start":
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="18" fill="{GOLD}" opacity="0.14"/>')
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10.5" fill="{PAPER}" '
                             f'stroke="{OXBLOOD}" stroke-width="4"/>')
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="{CHARCOAL}"/>')
                anchor = "start" if x < canvas.x + canvas.w - 190 else "end"
                label_x = x + 20 if anchor == "start" else x - 20
                svg, _ = _pill(label_x, y - 14, (feature.label or "START").upper(),
                               fill=CHARCOAL, stroke=OXBLOOD, color=PAPER, anchor=anchor)
            else:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="19" fill="{GOLD}" opacity="0.18"/>')
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11.5" fill="{CHARCOAL}" '
                             f'stroke="{GOLD}" stroke-width="4"/>')
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="{GOLD}"/>')
                anchor = "start" if x < canvas.x + canvas.w - 190 else "end"
                label_x = x + 20 if anchor == "start" else x - 20
                svg, _ = _pill(label_x, y + 12, (feature.label or "END").upper(),
                               fill=CHARCOAL, stroke=GOLD, color=GOLD, anchor=anchor)
            parts.append(svg)


def _metric_text(scene: Scene, name: str) -> str:
    for metric in scene.metrics:
        if metric.name == name:
            value = metric.value
            text = f"{value:,.2f}" if isinstance(value, float) else f"{value:,}"
            return f"{text} {metric.unit}"
    return "Not declared"


def _scale_bar(canvas: _Canvas) -> str:
    px_per_km = canvas.scale / 111.32
    choices = (0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0)
    km = min(choices, key=lambda item: abs(item * px_per_km - 120.0))
    length = km * px_per_km
    x0 = canvas.x + 24
    y0 = canvas.y + canvas.h - 38
    label = f"{km:g} km"
    return (f'<g font-family="{FONT}">'
            f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x0 + length:.1f}" y2="{y0:.1f}" '
            f'stroke="{PAPER}" stroke-width="1.6"/>'
            f'<line x1="{x0:.1f}" y1="{y0 - 5:.1f}" x2="{x0:.1f}" y2="{y0 + 5:.1f}" '
            f'stroke="{PAPER}" stroke-width="1.2"/>'
            f'<line x1="{x0 + length:.1f}" y1="{y0 - 5:.1f}" x2="{x0 + length:.1f}" y2="{y0 + 5:.1f}" '
            f'stroke="{PAPER}" stroke-width="1.2"/>'
            f'<text x="{x0:.1f}" y="{y0 - 10:.1f}" font-size="9.5" letter-spacing="1.1" '
            f'fill="{PAPER}" opacity="0.85">{_esc(label)}</text></g>')


def _source_lines(scene: Scene, x: float, y: float, width: int, line_height: float = 15.0) -> list[str]:
    items = [
        f"Source: {scene.source.system}",
        f"Dataset: {scene.source.dataset}",
        f"Snapshot: {scene.source.snapshot}",
        f"Licence: {scene.source.licence}",
        f"Attribution: {scene.source.attribution}",
        f"Data level: {scene.source.data_level}",
        f"Evidence kind: {scene.source.evidence_kind}",
    ]
    if scene.source.graph_sha256:
        items.append(f"Graph SHA-256: {scene.source.graph_sha256[:24]}")
    parts: list[str] = []
    cursor = y
    for item in items:
        for line in _wrap(item, width):
            parts.append(_text(x, cursor, line, size=10.3, fill=PAPER if cursor == y else MUTED))
            cursor += line_height
    return parts


def render_scene_svg(scene: Scene) -> str:
    """Render one deterministic SVG plate for a validated Scene."""
    width, height = 1600, 1000
    map_x, map_y, map_w, map_h = 56.0, 146.0, 980.0, 780.0
    side_x, side_w = 1072.0, 472.0
    canvas = _Canvas(scene.bbox, map_x, map_y, map_w, map_h, padding=28.0)
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" aria-labelledby="scene-title scene-desc">',
        f'<title id="scene-title">{_esc(scene.title)} - NORA visual engine scene</title>',
        f'<desc id="scene-desc">{_esc(scene.subtitle)} Provenance: {_esc(scene.source.attribution)} '
        f'{_esc(scene.source.licence)}. Claim scope: {_esc(scene.claim_scope)}.</desc>',
        f'<defs>{canvas.clip_def()}</defs>',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{BG}"/>',
        f'<rect x="0" y="0" width="{width}" height="5" fill="{OXBLOOD}"/>',
        f'<rect x="0" y="5" width="{width}" height="2" fill="{GOLD}" opacity="0.7"/>',
        _eyebrow(56, 44, "NORA // VISUAL ENGINE // SCIENTIFIC SCENE"),
        _text(56, 88, scene.title, size=38, weight=600, spacing=-0.5),
        _text(56, 116, scene.subtitle, size=12.5, fill=MUTED, weight=400),
    ]
    badge, _ = _pill(1544, 42, scene.claim_scope.upper(), fill="#101316", stroke=GOLD,
                     color=GOLD, anchor="end", font_size=10, pad_x=12, pad_y=7)
    parts.append(badge)
    parts.append(_text(1544, 88, f"data level: {scene.source.data_level} / evidence: {scene.source.evidence_kind}",
                       size=10.5, fill=MUTED, anchor="end"))
    if scene.source.graph_sha256:
        parts.append(_text(1544, 108, f"graph sha256 {scene.source.graph_sha256[:16]}...",
                           size=10.5, fill=PAPER, anchor="end", opacity=0.82))

    # Map frame and clipped geometry.
    parts.append(f'<rect x="{map_x:.1f}" y="{map_y:.1f}" width="{map_w:.1f}" height="{map_h:.1f}" '
                 f'rx="16" fill="{MAP_BG}" stroke="#34343C" stroke-width="1"/>')
    parts.append(f'<g clip-path="url(#{canvas.clip_id})">')
    west, south, east, north = scene.bbox
    lon_step = 0.05 if (east - west) <= 1.0 else 0.25
    lat_step = 0.025 if (north - south) <= 0.5 else 0.1
    lon = math.ceil(west / lon_step) * lon_step
    while lon <= east + 1e-9:
        x, _ = canvas.project(lon, canvas.lat0)
        parts.append(f'<line x1="{x:.1f}" y1="{map_y:.1f}" x2="{x:.1f}" y2="{map_y + map_h:.1f}" '
                     f'stroke="{GRID}" stroke-width="0.7" opacity="0.5"/>')
        lon += lon_step
    lat = math.ceil(south / lat_step) * lat_step
    while lat <= north + 1e-9:
        _, y = canvas.project(canvas.lon0, lat)
        parts.append(f'<line x1="{map_x:.1f}" y1="{y:.1f}" x2="{map_x + map_w:.1f}" y2="{y:.1f}" '
                     f'stroke="{GRID}" stroke-width="0.7" opacity="0.5"/>')
        lat += lat_step
    for layer in scene.layers:
        _draw_layer(layer, canvas, parts)
    parts.append('</g>')
    parts.append(_scale_bar(canvas))
    parts.append(f'<rect x="{map_x:.1f}" y="{map_y:.1f}" width="{map_w:.1f}" height="{map_h:.1f}" '
                 f'rx="16" fill="none" stroke="#4A4640" stroke-width="1.1"/>')
    chip, _ = _pill(map_x + 18, map_y + canvas.h - 78,
                    f"{scene.source.attribution} / {scene.source.licence}",
                    fill="#0E1114", stroke="#343B40", color=PAPER, font_size=9.2, pad_x=10, pad_y=6)
    parts.append(chip)

    # Sidebar card 1: scene metrics.
    parts.append(_card(side_x, 146, side_w, 186))
    parts.append(_eyebrow(side_x + 22, 176, "SCENE SUMMARY"))
    parts.append(_text(side_x + 22, 226, _metric_text(scene, "route_distance_km"), size=34, weight=600,
                       spacing=-0.7))
    parts.append(_text(side_x + 22, 248, "route distance / declared metric", size=10.5, fill=MUTED))
    parts.append(_text(side_x + side_w - 22, 226, _metric_text(scene, "route_total_min"), size=24,
                       weight=600, fill=GOLD, anchor="end"))
    parts.append(_text(side_x + side_w - 22, 248, "total including wait", size=10.5, fill=MUTED, anchor="end"))
    parts.append(f'<line x1="{side_x + 22:.1f}" y1="264" x2="{side_x + side_w - 22:.1f}" y2="264" '
                 f'stroke="#34343C" stroke-width="1"/>')
    parts.append(_text(side_x + 22, 286, f"{len(scene.layers)} layers / {scene.feature_count():,} features",
                       size=11.5, fill=PAPER))
    parts.append(_text(side_x + 22, 306, f"metrics: {', '.join(metric.name for metric in scene.metrics[:2])}",
                       size=9.8, fill=MUTED))

    # Sidebar card 2: provenance.
    parts.append(_card(side_x, 348, side_w, 264))
    parts.append(_eyebrow(side_x + 22, 378, "SOURCE PROVENANCE"))
    source_parts = _source_lines(scene, side_x + 22, 404, 44, 16.2)
    while len(source_parts) > 11:
        source_parts.pop()
    parts.extend(source_parts)

    # Sidebar card 3: evidence boundary.
    parts.append(_card(side_x, 628, side_w, 174))
    parts.append(_eyebrow(side_x + 22, 658, "EVIDENCE BOUNDARY"))
    parts.append(_text(side_x + 22, 684, f"Claim scope: {scene.claim_scope}", size=11.5, fill=PAPER, weight=600))
    parts.append(_text(side_x + 22, 704, "Scenario estimate. Not field evidence.", size=11, fill=GOLD))
    y = 728
    for line in (scene.assumptions[0] if scene.assumptions else "No assumption declared.",):
        for wrapped in _wrap(line, 62)[:2]:
            parts.append(_text(side_x + 22, y, wrapped, size=10.2, fill=MUTED))
            y += 15
    parts.append(_text(side_x + 22, 788, "Not operationally approved.", size=10.5, fill=PAPER))

    # Sidebar card 4: legend.
    parts.append(_card(side_x, 818, side_w, 108))
    parts.append(_eyebrow(side_x + 22, 846, "LEGEND"))
    parts.append(f'<line x1="{side_x + 22:.1f}" y1="868" x2="{side_x + 66:.1f}" y2="868" '
                 f'stroke="{GOLD}" stroke-width="3.2" stroke-linecap="round"/>')
    parts.append(_text(side_x + 78, 872, "route road", size=10.3, fill=PAPER))
    parts.append(f'<line x1="{side_x + 196:.1f}" y1="868" x2="{side_x + 240:.1f}" y2="868" '
                 f'stroke="{GOLD}" stroke-width="3.0" stroke-dasharray="7 5" stroke-linecap="round"/>')
    parts.append(_text(side_x + 252, 872, "route ferry", size=10.3, fill=PAPER))
    parts.append(f'<line x1="{side_x + 22:.1f}" y1="892" x2="{side_x + 66:.1f}" y2="892" '
                 f'stroke="{ROAD_CONTEXT}" stroke-width="1.3"/>')
    parts.append(_text(side_x + 78, 896, "context road", size=10.3, fill=PAPER))
    parts.append(f'<line x1="{side_x + 196:.1f}" y1="892" x2="{side_x + 240:.1f}" y2="892" '
                 f'stroke="{WATER_STROKE}" stroke-width="2.2"/>')
    parts.append(_text(side_x + 252, 896, "water / coast", size=10.3, fill=PAPER))
    parts.append(_text(side_x + 22, 916, "start and end markers use the oxblood / gold rings",
                       size=9.5, fill=MUTED))

    # Footer.
    parts.append(f'<line x1="56" y1="946" x2="1544" y2="946" stroke="#34343C" stroke-width="1"/>')
    parts.append(_text(56, 970, f"{scene.source.attribution} / {scene.source.licence} / snapshot "
                                 f"{scene.source.snapshot}", size=10.2, fill=MUTED))
    parts.append(_text(56, 988, "Deterministic scene from declared geometry. No operational approval.",
                       size=10.0, fill=MUTED, opacity=0.85))
    parts.append(_text(1544, 970, f"scene sha256 {scene.digest[:24]}...", size=10.0, fill=GOLD,
                       anchor="end", mono=True))
    parts.append(_text(1544, 988, f"operational_approved: false / review required", size=10.0,
                       fill=PAPER, anchor="end", opacity=0.86))
    parts.append("</svg>")
    return "".join(parts)
