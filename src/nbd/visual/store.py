"""File-backed store for rendered visual scenes and their scientific packets."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4
import os

from ..config import settings
from ..science import canonical_json, parse_json
from ..science.archive import EvidenceArchive
from .exchange import scene_to_geojson, scene_to_gltf
from .packet import ARTIFACT_FILES, ARTIFACT_NAMES, VISUAL_MANIFEST_SCHEMA, build_visual_packet, verify_visual_packet
from .render import render_scene_svg
from .scene import SCENE_ID, Scene, scene_from_osm_output


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


class VisualStore:
    """Store scenes under ``out/visual/<scene_id>/`` and archive scene bytes."""

    def __init__(self, out_dir: str | Path | None = None):
        self.out_dir = Path(out_dir) if out_dir is not None else settings().out_dir
        self.root = self.out_dir / "visual"
        self.archive = EvidenceArchive(self.out_dir / "science" / "archive")

    def scene_dir(self, scene_id: str, *, create: bool = False) -> Path:
        if not isinstance(scene_id, str) or SCENE_ID.fullmatch(scene_id) is None:
            raise ValueError("scene_id must match [a-z0-9][a-z0-9._-]{0,63}")
        directory = self.root / scene_id
        if directory.is_symlink():
            raise ValueError("visual scene directory may not be a symlink")
        if create:
            directory.mkdir(parents=True, exist_ok=True)
        return directory

    def render(self, scene: Scene) -> dict[str, Any]:
        directory = self.scene_dir(scene.scene_id, create=True)
        _write_atomic(directory / "scene.json", canonical_json(scene.to_dict()))
        _write_atomic(directory / "plate.svg", render_scene_svg(scene))
        _write_atomic(directory / "scene.gltf", canonical_json(scene_to_gltf(scene)))
        _write_atomic(directory / "scene.geojson", canonical_json(scene_to_geojson(scene)))
        packet = build_visual_packet(scene, directory, archive=self.archive)
        _write_atomic(directory / "visual_manifest.json", canonical_json(packet))
        return packet

    def render_osm(self, osm_dir: str | Path, *, scene_id: str | None = None) -> dict[str, Any]:
        return self.render(scene_from_osm_output(osm_dir, scene_id=scene_id))

    def get(self, scene_id: str) -> dict[str, Any] | None:
        if not isinstance(scene_id, str) or SCENE_ID.fullmatch(scene_id) is None:
            return None
        path = self.root / scene_id / "visual_manifest.json"
        if not path.is_file():
            return None
        packet = parse_json(path.read_text(encoding="utf-8"))
        if not isinstance(packet, dict) or packet.get("schema") != VISUAL_MANIFEST_SCHEMA:
            raise ValueError("visual manifest is malformed")
        return packet

    def list_scenes(self, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be an integer from 1 to 200")
        if not self.root.is_dir():
            return []
        scenes: list[dict[str, Any]] = []
        for directory in sorted((item for item in self.root.iterdir()
                                 if item.is_dir() and not item.is_symlink()),
                                key=lambda item: item.name):
            manifest_path = directory / "visual_manifest.json"
            if not manifest_path.is_file():
                continue
            packet = parse_json(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(packet, dict) or packet.get("schema") != VISUAL_MANIFEST_SCHEMA:
                raise ValueError(f"visual manifest is malformed: {directory.name}")
            if packet.get("scene_id") != directory.name:
                raise ValueError(f"visual manifest directory mismatch: {directory.name}")
            scenes.append({
                "scene_id": packet["scene_id"], "title": packet.get("title", ""),
                "scene_sha256": packet.get("scene_sha256", ""),
                "evidence_tier": packet.get("evidence_tier"),
                "evidence_kind": packet.get("evidence_kind"),
                "claim_scope": packet.get("claim_scope"),
                "artifacts": {key: value.get("path") for key, value in packet.get("artifacts", {}).items()
                              if isinstance(value, dict)},
                "operational_approved": False,
            })
            if len(scenes) >= limit:
                break
        return scenes

    def verify(self, scene_id: str) -> dict[str, Any]:
        try:
            directory = self.scene_dir(scene_id)
        except ValueError:
            return {"integrity_passed": False, "failed_checks": ["scene_id"],
                    "review_eligible": False, "operational_approved": False}
        if not (directory / "visual_manifest.json").is_file():
            return {"integrity_passed": False, "failed_checks": ["scene_not_found"],
                    "scene_id": scene_id, "review_eligible": False,
                    "operational_approved": False}
        return verify_visual_packet(directory)

    def read_artifact(self, scene_id: str, filename: str) -> Path | None:
        if filename not in ARTIFACT_NAMES:
            return None
        integrity = self.verify(scene_id)
        if not integrity.get("integrity_passed"):
            return None
        target = self.root / scene_id / filename
        if target.is_symlink() or not target.is_file():
            return None
        return target
