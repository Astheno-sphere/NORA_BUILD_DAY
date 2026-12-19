"""Exchange formats for visual scenes: GeoJSON for GIS and glTF for 3D tools.

Both exporters are deterministic and contain declared provenance. The glTF
export uses local east/north metres at Z=0; it carries no terrain, bathymetry
or measured altitude claim.
"""
from __future__ import annotations

import base64
import math
import struct
from typing import Any

from .scene import LineGeometry, PointGeometry, PolygonGeometry, Scene

_MATERIALS = {
    "water": (0.106, 0.176, 0.208, 1.0),
    "coastline": (0.400, 0.514, 0.557, 1.0),
    "context-road": (0.451, 0.424, 0.396, 1.0),
    "route-road": (0.788, 0.635, 0.153, 1.0),
    "route-ferry": (0.788, 0.635, 0.153, 0.71),
    "place": (0.784, 0.757, 0.710, 1.0),
    "marker-start": (0.965, 0.945, 0.906, 1.0),
    "marker-end": (0.788, 0.635, 0.153, 1.0),
}


def scene_to_geojson(scene: Scene) -> dict[str, Any]:
    """Return a FeatureCollection for QGIS, GeoPandas and other GIS tools."""
    features: list[dict[str, Any]] = []
    common = {
        "scene_id": scene.scene_id,
        "claim_scope": scene.claim_scope,
        "operational_approved": False,
        "source_system": scene.source.system,
        "source_snapshot": scene.source.snapshot,
        "licence": scene.source.licence,
        "attribution": scene.source.attribution,
        "data_level": scene.source.data_level,
        "evidence_kind": scene.source.evidence_kind,
        "graph_sha256": scene.source.graph_sha256,
    }
    for layer in scene.layers:
        for feature in layer.features:
            props = dict(common, layer_id=layer.id, role=layer.role, style=layer.style,
                         feature_id=feature.id, label=feature.label)
            if isinstance(feature, LineGeometry):
                geometry = {"type": "LineString",
                            "coordinates": [[lon, lat] for lon, lat in feature.coords]}
            elif isinstance(feature, PointGeometry):
                geometry = {"type": "Point", "coordinates": [feature.lon, feature.lat]}
            elif isinstance(feature, PolygonGeometry):
                geometry = {"type": "Polygon",
                            "coordinates": [[[lon, lat] for lon, lat in ring] for ring in feature.rings]}
            else:
                continue
            features.append({"type": "Feature", "properties": props, "geometry": geometry})
    return {
        "type": "FeatureCollection",
        "name": scene.scene_id,
        "metadata": dict(common, title=scene.title, bbox=list(scene.bbox), crs="EPSG:4326",
                         scene_sha256=scene.digest),
        "features": features,
    }


def _f32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


def scene_to_gltf(scene: Scene) -> dict[str, Any]:
    """Return a self-contained glTF 2.0 scene with embedded geometry.

    Coordinates are local metres on an equirectangular tangent plane at the
    scene bbox centre. All heights are Z=0. Lines use LINE_STRIP, polygon rings
    use LINE_LOOP and markers use POINTS. Materials use the project palette.
    """
    west, south, east, north = scene.bbox
    lon0 = (west + east) / 2.0
    lat0 = (south + north) / 2.0
    kx = math.cos(math.radians(lat0))
    metres_per_degree = 111_320.0

    def local(lon: float, lat: float) -> tuple[float, float, float]:
        return (_f32((lon - lon0) * metres_per_degree * kx),
                _f32((lat - lat0) * metres_per_degree), _f32(0.0))

    buffer = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    primitives: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    material_index: dict[str, int] = {}

    def material(style: str) -> int:
        key = style if style in _MATERIALS else "place"
        if key not in material_index:
            color = _MATERIALS[key]
            material_index[key] = len(materials)
            materials.append({
                "name": key,
                "pbrMetallicRoughness": {
                    "baseColorFactor": list(color), "metallicFactor": 0.0, "roughnessFactor": 1.0,
                },
                "doubleSided": True,
            })
        return material_index[key]

    def add_primitive(points: list[tuple[float, float, float]], mode: int, style: str) -> None:
        if not points:
            return
        offset = len(buffer)
        padding = (-offset) % 4
        if padding:
            buffer.extend(b"\x00" * padding)
            offset += padding
        xs: list[float] = []
        ys: list[float] = []
        zs: list[float] = []
        for x, y, z in points:
            buffer.extend(struct.pack("<3f", x, y, z))
            xs.append(x)
            ys.append(y)
            zs.append(z)
        buffer_views.append({
            "buffer": 0, "byteOffset": offset, "byteLength": len(points) * 12, "target": 34962,
        })
        accessor_index = len(accessors)
        accessors.append({
            "bufferView": len(buffer_views) - 1, "componentType": 5126, "count": len(points),
            "type": "VEC3", "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)],
        })
        primitives.append({
            "attributes": {"POSITION": accessor_index}, "mode": mode, "material": material(style),
        })

    for layer in scene.layers:
        for feature in layer.features:
            if isinstance(feature, LineGeometry):
                add_primitive([local(lon, lat) for lon, lat in feature.coords], 1, layer.style)
            elif isinstance(feature, PointGeometry):
                add_primitive([local(feature.lon, feature.lat)], 0, layer.style)
            elif isinstance(feature, PolygonGeometry):
                for ring in feature.rings:
                    coords = list(ring)
                    if len(coords) > 1 and coords[0] == coords[-1]:
                        coords = coords[:-1]
                    add_primitive([local(lon, lat) for lon, lat in coords], 2, layer.style)

    while len(buffer) % 4:
        buffer.append(0)
    encoded = base64.b64encode(bytes(buffer)).decode("ascii")
    return {
        "asset": {"version": "2.0", "generator": "NORA visual engine"},
        "scene": 0,
        "scenes": [{"name": scene.scene_id, "nodes": [0]}],
        "nodes": [{"name": scene.scene_id, "mesh": 0}],
        "meshes": [{"name": f"{scene.scene_id}-geometry", "primitives": primitives}],
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(buffer), "uri": "data:application/octet-stream;base64," + encoded}],
        "extras": {
            "scene_id": scene.scene_id,
            "title": scene.title,
            "scene_sha256": scene.digest,
            "bbox_wgs84": list(scene.bbox),
            "crs": "local equirectangular metres from EPSG:4326",
            "origin_lon_lat": [lon0, lat0],
            "metres_per_degree": metres_per_degree,
            "height_note": "Z=0; no terrain, bathymetry or altitude claim",
            "claim_scope": scene.claim_scope,
            "operational_approved": False,
            "source": scene.source.to_dict(),
        },
    }
