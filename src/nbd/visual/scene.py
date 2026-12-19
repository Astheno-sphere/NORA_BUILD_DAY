"""Scientific visual scene contract and OSM-to-scene builder.

A scene is canonical JSON in EPSG:4326 with labelled source provenance and
explicit claim limits. It can be rendered to a deterministic SVG plate and
exported to glTF or GeoJSON for external tools. No scene is operationally
approved and a scene does not prove field validity.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Any

from ..science import Metric, parse_json, sha256_json

SCENE_SCHEMA = "nbd.visual.scene.v1"
SCENE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
_DATA_LEVELS = frozenset({"live", "cache", "synthetic", "derived", "unknown"})
_EVIDENCE_KINDS = frozenset({"assumed", "synthetic", "derived", "reference", "observed"})
_KINDS = frozenset({"line", "point", "polygon"})


def _text(value: Any, field: str, maximum: int = 300, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not allow_empty and not value.strip():
        raise ValueError(f"{field} must not be empty")
    if len(value) > maximum:
        raise ValueError(f"{field} has more than {maximum} characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{field} may not contain control characters")
    return value


def _coord(point: Any, field: str = "coordinate") -> tuple[float, float]:
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        raise ValueError(f"{field} must be a [lon, lat] pair")
    lon, lat = point
    if type(lon) not in (int, float) or type(lat) not in (int, float):
        raise TypeError(f"{field} values must be numbers")
    lon, lat = float(lon), float(lat)
    if not math.isfinite(lon) or not math.isfinite(lat):
        raise ValueError(f"{field} values must be finite")
    if not -180.0 <= lon <= 180.0 or not -90.0 <= lat <= 90.0:
        raise ValueError(f"{field} is outside the WGS84 range")
    return lon, lat


def _bbox(value: Any) -> tuple[float, float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("bbox must be [west, south, east, north]")
    if any(type(item) not in (int, float) for item in value):
        raise TypeError("bbox values must be numbers")
    west, south, east, north = (float(item) for item in value)
    if not all(math.isfinite(item) for item in (west, south, east, north)):
        raise ValueError("bbox values must be finite")
    if not (-180.0 <= west < east <= 180.0 and -90.0 <= south < north <= 90.0):
        raise ValueError("bbox must satisfy -180 <= west < east <= 180 and -90 <= south < north <= 90")
    return west, south, east, north


@dataclass(frozen=True)
class SceneSource:
    system: str
    dataset: str
    snapshot: str
    licence: str
    attribution: str
    data_level: str
    evidence_kind: str
    graph_sha256: str = ""
    raw_sha256: str = ""

    def __post_init__(self) -> None:
        for field in ("system", "dataset", "snapshot", "licence", "attribution"):
            _text(getattr(self, field), field, 300)
        if self.data_level not in _DATA_LEVELS:
            raise ValueError("data_level must be one of " + ", ".join(sorted(_DATA_LEVELS)))
        if self.evidence_kind not in _EVIDENCE_KINDS:
            raise ValueError("evidence_kind must be one of " + ", ".join(sorted(_EVIDENCE_KINDS)))
        for field in ("graph_sha256", "raw_sha256"):
            _text(getattr(self, field), field, 128, allow_empty=True)

    @classmethod
    def from_dict(cls, data: Any) -> SceneSource:
        fields = {"system", "dataset", "snapshot", "licence", "attribution",
                  "data_level", "evidence_kind", "graph_sha256", "raw_sha256"}
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError("scene source has unexpected fields")
        return cls(**data)

    def to_dict(self) -> dict[str, str]:
        return {
            "system": self.system, "dataset": self.dataset, "snapshot": self.snapshot,
            "licence": self.licence, "attribution": self.attribution,
            "data_level": self.data_level, "evidence_kind": self.evidence_kind,
            "graph_sha256": self.graph_sha256, "raw_sha256": self.raw_sha256,
        }


@dataclass(frozen=True)
class LineGeometry:
    id: str
    coords: tuple[tuple[float, float], ...]
    label: str = ""

    def __post_init__(self) -> None:
        _text(self.id, "feature id", 120)
        _text(self.label, "feature label", 200, allow_empty=True)
        try:
            coords = tuple(_coord(point, "line coordinate") for point in self.coords)
        except TypeError:
            raise ValueError("line coords must be a sequence of [lon, lat] pairs") from None
        if len(coords) < 2:
            raise ValueError("a line needs at least two coordinates")
        object.__setattr__(self, "coords", coords)

    @classmethod
    def from_dict(cls, data: Any) -> LineGeometry:
        if not isinstance(data, dict) or set(data) != {"id", "coords", "label"}:
            raise ValueError("line feature has unexpected fields")
        if not isinstance(data["coords"], list):
            raise ValueError("line coords must be a list")
        return cls(data["id"], tuple(tuple(item) for item in data["coords"]), data["label"])

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "coords": [[lon, lat] for lon, lat in self.coords], "label": self.label}


@dataclass(frozen=True)
class PointGeometry:
    id: str
    lon: float
    lat: float
    label: str = ""

    def __post_init__(self) -> None:
        _text(self.id, "feature id", 120)
        _text(self.label, "feature label", 200, allow_empty=True)
        lon, lat = _coord((self.lon, self.lat), "point coordinate")
        object.__setattr__(self, "lon", lon)
        object.__setattr__(self, "lat", lat)

    @classmethod
    def from_dict(cls, data: Any) -> PointGeometry:
        if not isinstance(data, dict) or set(data) != {"id", "lon", "lat", "label"}:
            raise ValueError("point feature has unexpected fields")
        return cls(data["id"], data["lon"], data["lat"], data["label"])

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "lon": self.lon, "lat": self.lat, "label": self.label}


@dataclass(frozen=True)
class PolygonGeometry:
    id: str
    rings: tuple[tuple[tuple[float, float], ...], ...]
    label: str = ""

    def __post_init__(self) -> None:
        _text(self.id, "feature id", 120)
        _text(self.label, "feature label", 200, allow_empty=True)
        if not isinstance(self.rings, (list, tuple)) or not self.rings:
            raise ValueError("a polygon needs at least one ring")
        clean_rings = []
        for ring in self.rings:
            coords = tuple(_coord(point, "polygon coordinate") for point in ring)
            if len(coords) < 4 or coords[0] != coords[-1]:
                raise ValueError("a polygon ring needs at least four points and must be closed")
            clean_rings.append(coords)
        object.__setattr__(self, "rings", tuple(clean_rings))

    @classmethod
    def from_dict(cls, data: Any) -> PolygonGeometry:
        if not isinstance(data, dict) or set(data) != {"id", "rings", "label"}:
            raise ValueError("polygon feature has unexpected fields")
        if not isinstance(data["rings"], list):
            raise ValueError("polygon rings must be a list")
        rings = tuple(tuple(tuple(point) for point in ring) for ring in data["rings"])
        return cls(data["id"], rings, data["label"])

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "rings": [[[lon, lat] for lon, lat in ring] for ring in self.rings],
                "label": self.label}


_GEOMETRY = {"line": LineGeometry, "point": PointGeometry, "polygon": PolygonGeometry}


@dataclass(frozen=True)
class SceneLayer:
    id: str
    role: str
    kind: str
    style: str
    features: tuple[LineGeometry | PointGeometry | PolygonGeometry, ...]

    def __post_init__(self) -> None:
        _text(self.id, "layer id", 80)
        _text(self.role, "layer role", 80)
        _text(self.style, "layer style", 80)
        if self.kind not in _KINDS:
            raise ValueError("layer kind must be line, point or polygon")
        features = tuple(self.features)
        expected = _GEOMETRY[self.kind]
        if not features:
            raise ValueError("a scene layer needs at least one feature")
        if any(not isinstance(feature, expected) for feature in features):
            raise TypeError(f"a {self.kind} layer needs {expected.__name__} features")
        if len({feature.id for feature in features}) != len(features):
            raise ValueError("feature ids must be unique within a layer")
        object.__setattr__(self, "features", features)

    @classmethod
    def from_dict(cls, data: Any) -> SceneLayer:
        fields = {"id", "role", "kind", "style", "features"}
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError("scene layer has unexpected fields")
        kind = data["kind"]
        if kind not in _KINDS:
            raise ValueError("layer kind must be line, point or polygon")
        if not isinstance(data["features"], list):
            raise ValueError("layer features must be a list")
        geometry = _GEOMETRY[kind]
        return cls(data["id"], data["role"], kind, data["style"],
                   tuple(geometry.from_dict(item) for item in data["features"]))

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "role": self.role, "kind": self.kind, "style": self.style,
                "features": [feature.to_dict() for feature in self.features]}


@dataclass(frozen=True)
class Scene:
    scene_id: str
    title: str
    subtitle: str
    bbox: tuple[float, float, float, float]
    source: SceneSource
    claim_scope: str
    layers: tuple[SceneLayer, ...]
    metrics: tuple[Metric, ...]
    assumptions: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    operational_approved: bool = False

    def __post_init__(self) -> None:
        if type(self.scene_id) is not str or SCENE_ID.fullmatch(self.scene_id) is None:
            raise ValueError("scene_id must match [a-z0-9][a-z0-9._-]{0,63}")
        _text(self.title, "title", 160)
        _text(self.subtitle, "subtitle", 300, allow_empty=True)
        bbox = _bbox(self.bbox)
        if not isinstance(self.source, SceneSource):
            raise TypeError("source must be a SceneSource")
        _text(self.claim_scope, "claim_scope", 80)
        layers = tuple(self.layers)
        if not layers or any(not isinstance(layer, SceneLayer) for layer in layers):
            raise TypeError("layers must contain at least one SceneLayer")
        if len({layer.id for layer in layers}) != len(layers):
            raise ValueError("layer ids must be unique")
        all_feature_ids = [feature.id for layer in layers for feature in layer.features]
        if len(set(all_feature_ids)) != len(all_feature_ids):
            raise ValueError("feature ids must be unique across the scene")
        metrics = tuple(self.metrics)
        if not metrics or any(not isinstance(metric, Metric) for metric in metrics):
            raise TypeError("metrics must contain at least one Metric")
        if len({metric.name for metric in metrics}) != len(metrics):
            raise ValueError("metric names must be unique")
        assumptions = tuple(_text(item, "assumption", 300) for item in self.assumptions)
        limitations = tuple(_text(item, "limitation", 300) for item in self.limitations)
        if type(self.operational_approved) is not bool or self.operational_approved:
            raise ValueError("a visual scene cannot be operationally approved")
        object.__setattr__(self, "bbox", bbox)
        object.__setattr__(self, "layers", layers)
        object.__setattr__(self, "metrics", metrics)
        object.__setattr__(self, "assumptions", assumptions)
        object.__setattr__(self, "limitations", limitations)

    @classmethod
    def from_dict(cls, data: Any) -> Scene:
        fields = {"schema", "scene_id", "title", "subtitle", "bbox", "source", "claim_scope",
                  "metrics", "layers", "assumptions", "limitations", "operational_approved"}
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError("scene object has unexpected fields")
        if data["schema"] != SCENE_SCHEMA:
            raise ValueError("unsupported visual scene schema")
        if not isinstance(data["metrics"], list) or not isinstance(data["layers"], list):
            raise ValueError("scene metrics and layers must be lists")
        if not isinstance(data["assumptions"], list) or not isinstance(data["limitations"], list):
            raise ValueError("scene assumptions and limitations must be lists")
        return cls(
            scene_id=data["scene_id"], title=data["title"], subtitle=data["subtitle"],
            bbox=tuple(data["bbox"]), source=SceneSource.from_dict(data["source"]),
            claim_scope=data["claim_scope"],
            layers=tuple(SceneLayer.from_dict(item) for item in data["layers"]),
            metrics=tuple(Metric.from_dict(item) for item in data["metrics"]),
            assumptions=tuple(data["assumptions"]), limitations=tuple(data["limitations"]),
            operational_approved=data["operational_approved"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCENE_SCHEMA, "scene_id": self.scene_id, "title": self.title,
            "subtitle": self.subtitle, "bbox": list(self.bbox), "source": self.source.to_dict(),
            "claim_scope": self.claim_scope,
            "layers": [layer.to_dict() for layer in self.layers],
            "metrics": [metric.to_dict() for metric in self.metrics],
            "assumptions": list(self.assumptions), "limitations": list(self.limitations),
            "operational_approved": False,
        }

    @property
    def digest(self) -> str:
        return sha256_json(self.to_dict())

    def feature_count(self) -> int:
        return sum(len(layer.features) for layer in self.layers)


def _read_json(path: Path, *, required: bool = True) -> Any:
    if not path.is_file():
        if required:
            raise FileNotFoundError(f"required visual input is missing: {path.name}")
        return None
    return parse_json(path.read_text(encoding="utf-8"))


def _lines_from_geometry(geometry: Any) -> list[list[list[float]]]:
    if not isinstance(geometry, dict):
        return []
    kind = geometry.get("type")
    coords = geometry.get("coordinates")
    if kind == "LineString" and isinstance(coords, list):
        return [coords]
    if kind == "MultiLineString" and isinstance(coords, list):
        return [line for line in coords if isinstance(line, list)]
    return []


def _fallback_bbox(layers: list[SceneLayer]) -> tuple[float, float, float, float]:
    points: list[tuple[float, float]] = []
    for layer in layers:
        for feature in layer.features:
            if isinstance(feature, LineGeometry):
                points.extend(feature.coords)
            elif isinstance(feature, PointGeometry):
                points.append((feature.lon, feature.lat))
            else:
                for ring in feature.rings:
                    points.extend(ring)
    if not points:
        raise ValueError("cannot derive a scene bbox without geometry")
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    pad_x = max(0.002, (max(xs) - min(xs)) * 0.08)
    pad_y = max(0.002, (max(ys) - min(ys)) * 0.08)
    return _bbox((min(xs) - pad_x, min(ys) - pad_y, max(xs) + pad_x, max(ys) + pad_y))


def _scene_slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:64] or "osm-route"


def _positive_metric(name: str, value: Any, unit: str, digits: int = 3) -> Metric | None:
    if type(value) not in (int, float):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return Metric(name, round(number, digits), unit)


def scene_from_osm_output(out_dir: str | Path, *, scene_id: str | None = None) -> Scene:
    """Build a validated visual scene from an OSM twin slice output folder.

    Reads the stored manifest, route, route GeoJSON, map context and graph
    edges. No raw OSM input is re-interpreted and no speed or timetable claim is
    added. The OSM slice keeps its own `data_level` and attribution.
    """
    base = Path(out_dir)
    if not base.is_dir():
        raise FileNotFoundError(f"OSM slice directory does not exist: {base}")
    manifest = _read_json(base / "manifest.json")
    route = _read_json(base / "route.json")
    geojson = _read_json(base / "route.geojson")
    if not isinstance(manifest, dict) or not isinstance(route, dict) or not isinstance(geojson, dict):
        raise ValueError("OSM slice manifest, route and route.geojson must be JSON objects")
    features = geojson.get("features")
    if not isinstance(features, list):
        raise ValueError("route.geojson has no feature list")

    route_road: list[LineGeometry] = []
    route_ferry: list[LineGeometry] = []
    markers: dict[str, list[PointGeometry]] = {"start": [], "end": []}
    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        role = str(props.get("role") or "")
        if role in ("route_road", "route_ferry"):
            target = route_road if role == "route_road" else route_ferry
            for line_number, coords in enumerate(_lines_from_geometry(geometry)):
                if len(coords) >= 2:
                    target.append(LineGeometry(f"{role.replace('_', '-')}-{index}-{line_number}",
                                               tuple(tuple(point) for point in coords)))
        elif role in ("start", "end") and geometry.get("type") == "Point":
            coords = geometry.get("coordinates") or []
            if len(coords) == 2:
                label = str(props.get("name") or route.get(role, {}).get("label") or role.title())
                markers[role].append(PointGeometry(f"{role}-marker", coords[0], coords[1], label))

    layers: list[SceneLayer] = []
    water = _read_json(base / "water.json", required=False)
    if isinstance(water, list) and water:
        polygons: list[PolygonGeometry] = []
        for item in water:
            if not isinstance(item, dict):
                continue
            rings = item.get("rings") or []
            if not rings:
                continue
            try:
                polygons.append(PolygonGeometry(str(item.get("id") or f"water-{len(polygons)}"),
                                                tuple(tuple(tuple(point) for point in ring) for ring in rings),
                                                str(item.get("name") or "")))
            except (TypeError, ValueError):
                continue
        if polygons:
            layers.append(SceneLayer("water", "water", "polygon", "water", tuple(polygons)))

    coastline = _read_json(base / "coastline.json", required=False)
    if isinstance(coastline, list) and coastline:
        lines: list[LineGeometry] = []
        for item in coastline:
            if not isinstance(item, dict):
                continue
            coords = item.get("coords") or []
            if len(coords) >= 2:
                lines.append(LineGeometry(f"coast-{item.get('id', len(lines))}",
                                          tuple(tuple(point) for point in coords),
                                          str(item.get("name") or "")))
        if lines:
            layers.append(SceneLayer("coastline", "coastline", "line", "coastline", tuple(lines)))

    graph_path = base / "graph.parquet"
    if graph_path.is_file():
        import pandas as pd

        frame = pd.read_parquet(graph_path, columns=["edge_id", "ferry", "geometry_json"])
        roads: list[LineGeometry] = []
        for row in frame.itertuples(index=False):
            if bool(row.ferry):
                continue
            coords = json.loads(row.geometry_json)
            if len(coords) >= 2:
                roads.append(LineGeometry(str(row.edge_id), tuple(tuple(point) for point in coords)))
        if roads:
            layers.append(SceneLayer("context-roads", "context_roads", "line", "context-road",
                                     tuple(roads)))

    places = _read_json(base / "places.json", required=False)
    if isinstance(places, list) and places:
        points: list[PointGeometry] = []
        for index, item in enumerate(places):
            if not isinstance(item, dict):
                continue
            color = str(item.get("name") or "")
            try:
                points.append(PointGeometry(f"place-{index:04d}", item["lon"], item["lat"], color))
            except (KeyError, TypeError, ValueError):
                continue
        if points:
            layers.append(SceneLayer("places", "places", "point", "place", tuple(points)))

    if route_road:
        layers.append(SceneLayer("route-road", "route_road", "line", "route-road", tuple(route_road)))
    if route_ferry:
        layers.append(SceneLayer("route-ferry", "route_ferry", "line", "route-ferry", tuple(route_ferry)))
    if markers["start"]:
        layers.append(SceneLayer("start-marker", "start", "point", "marker-start",
                                 tuple(markers["start"])))
    if markers["end"]:
        layers.append(SceneLayer("end-marker", "end", "point", "marker-end",
                                 tuple(markers["end"])))
    if not layers:
        raise ValueError("route.geojson and map context produced no scene geometry")

    view = manifest.get("view_bbox_wgs84")
    bbox = _bbox(view) if view is not None else _fallback_bbox(layers)

    start_label = str(route.get("from", {}).get("label") or "Start")
    end_label = str(route.get("to", {}).get("label") or "End")
    title = f"{start_label} to {end_label}"
    subtitle = "Deterministic route scene from stored OSM graph edges, water and coastline context"
    data_level = str(manifest.get("data_level") or "cache")
    if data_level not in _DATA_LEVELS:
        data_level = "unknown"
    evidence_kind = "synthetic" if data_level == "synthetic" else "derived"
    source = SceneSource(
        system=str(manifest.get("source") or "OpenStreetMap via Overpass API"),
        dataset=f"OSM graph route {manifest.get('place') or ''}".strip(),
        snapshot=str(manifest.get("source_timestamp_osm_base") or "unknown"),
        licence=str(manifest.get("licence") or "ODbL 1.0"),
        attribution=str(manifest.get("attribution") or "OpenStreetMap contributors"),
        data_level=data_level, evidence_kind=evidence_kind,
        graph_sha256=str(manifest.get("graph_hash") or ""),
        raw_sha256=str(manifest.get("raw_sha256") or ""),
    )

    metrics: list[Metric] = []
    for name, key, unit, digits in (
        ("route_distance_km", "distance_m", "km", 3),
        ("route_total_min", "total_s", "min", 2),
        ("route_drive_min", "drive_s", "min", 2),
        ("route_ferry_min", "ferry_s", "min", 2),
        ("route_ferry_wait_min", "ferry_wait_s", "min", 2),
    ):
        raw = route.get(key)
        if name.endswith("_km") and type(raw) in (int, float):
            raw = float(raw) / 1000.0
        elif name.endswith("_min") and type(raw) in (int, float):
            raw = float(raw) / 60.0
        metric = _positive_metric(name, raw, unit, digits)
        if metric is not None:
            metrics.append(metric)
    graph_edges = manifest.get("edges")
    if type(graph_edges) is int and graph_edges >= 0:
        metrics.append(Metric("graph_edges", graph_edges, "edges"))
    metrics.append(Metric("visual_layers", len(layers), "layers"))
    metrics.append(Metric("visual_features", sum(len(layer.features) for layer in layers), "features"))

    assumptions: list[str] = [
        "Route follows stored OSM graph edge geometry. It is not a measured trip.",
        "No terrain, bathymetry or real-time traffic is represented.",
    ]
    speed_factor = route.get("speed_factor")
    if type(speed_factor) in (int, float) and math.isfinite(float(speed_factor)):
        assumptions.append(f"Road speed factor {float(speed_factor):.2f} is a scenario input.")
    wait_policy = route.get("wait_policy")
    if isinstance(wait_policy, str) and wait_policy.strip():
        assumptions.append(f"Ferry wait policy: {wait_policy.strip()[:200]}.")
    twin_manifest = _read_json(base / "twin_manifest.json", required=False)
    if isinstance(twin_manifest, dict) and isinstance(twin_manifest.get("assumptions"), list):
        for item in twin_manifest["assumptions"][:8]:
            if isinstance(item, str) and item.strip() and len(item) <= 300:
                if item not in assumptions:
                    assumptions.append(item)
    assumptions = assumptions[:12]
    limitations = [
        "Scenario estimate from declared geometry. Not field evidence and not operational approval.",
        "Independent visual and metric-unit review are not done for this scene.",
    ]

    resolved_id = scene_id if scene_id is not None else _scene_slug(f"{start_label}-{end_label}-route")
    return Scene(
        scene_id=resolved_id, title=title, subtitle=subtitle, bbox=bbox, source=source,
        claim_scope="scenario_estimate", layers=tuple(layers), metrics=tuple(metrics),
        assumptions=tuple(assumptions), limitations=tuple(limitations),
        operational_approved=False,
    )
