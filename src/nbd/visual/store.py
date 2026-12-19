"""Integrity-gated storage for visual scenes.

Each scene lives under `out/visual/<scene_id>/`. List and read paths verify
the packet before returning data. Symlinks and unexpected filenames are refused.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from ..science import parse_json, sha256_file
from .exchange import scene_to_geojson, scene_to_gltf
from .packet import ARTIFACT_FILES, build_visual_packet, verify_visual_packet
from .render import render_scene_svg
from .scene import SCENE_ID, Scene


class VisualStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _dir(self, scene_id: str) -> Path:
        if type(scene_id) is not str or SCENE_ID.fullmatch(scene_id) is None:
            raise ValueError("visual scene id is invalid")
        return self.root / scene_id

    def save_scene(self, scene: Scene) -> dict[str, Any]:
        """Write deterministic artifacts and the kernel packet. Returns the manifest."""
        directory = self._dir(scene.scene_id)
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError("visual scene path is not a safe directory")
        directory.mkdir(parents=True, exist_ok=True)
        for name in (*(filename for filename, _ in ARTIFACT_FILES.values()),
                     "visual_manifest.json"):
            target = directory / name
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise ValueError(f"visual artifact path is not a regular file: {name}")
        # The manifest is written last so a partial write is never listed as valid.
        (directory / "scene.json").write_text(
            json.dumps(scene.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (directory / "plate.svg").write_text(render_scene_svg(scene), encoding="utf-8")
        (directory / "scene.gltf").write_text(
            json.dumps(scene_to_gltf(scene), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (directory / "scene.geojson").write_text(
            json.dumps(scene_to_geojson(scene), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        packet = build_visual_packet(scene, directory)
        if not packet["verification"]["passed"]:
            raise ValueError("visual scene failed kernel verification: "
                             + ", ".join(packet["verification"].get("errors", [])))
        (directory / "visual_manifest.json").write_text(
            json.dumps(packet, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return packet

    def verify_scene(self, scene_id: str) -> dict[str, Any]:
        directory = self._dir(scene_id)
        if directory.is_symlink() or not directory.is_dir():
            return {"integrity_passed": False, "failed_checks": ["missing_scene"],
                    "scene_id": scene_id, "review_eligible": False,
                    "operational_approved": False}
        verdict = verify_visual_packet(directory)
        verdict["scene_id"] = scene_id
        return verdict

    def list_scenes(self) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for directory in sorted(self.root.iterdir()):
            if directory.is_symlink() or not directory.is_dir():
                continue
            manifest = directory / "visual_manifest.json"
            if manifest.is_symlink() or not manifest.is_file():
                continue
            verdict = verify_visual_packet(directory)
            if not verdict["integrity_passed"]:
                continue
            items.append({
                "scene_id": verdict["scene_id"], "scene_sha256": verdict["scene_sha256"],
                "claim_scope": verdict.get("claim_scope"),
                "evidence_tier": verdict.get("evidence_tier"),
                "evidence_kind": verdict.get("evidence_kind"),
                "review_eligible": False, "operational_approved": False,
                "artifacts": [f"/api/visual/scenes/{directory.name}/{name}"
                              for name, _ in ARTIFACT_FILES.values()],
                "manifest": f"/api/visual/scenes/{directory.name}",
            })
        return items

    def read_scene(self, scene_id: str) -> dict[str, Any] | None:
        directory = self._dir(scene_id)
        if directory.is_symlink() or not directory.is_dir():
            return None
        if not verify_visual_packet(directory)["integrity_passed"]:
            return None
        return parse_json((directory / "visual_manifest.json").read_text(encoding="utf-8"))

    def read_artifact(self, scene_id: str, filename: str) -> tuple[bytes, str] | None:
        directory = self._dir(scene_id)
        if directory.is_symlink() or not directory.is_dir():
            return None
        by_name = {name: media_type for name, media_type in ARTIFACT_FILES.values()}
        media_type = by_name.get(filename)
        if media_type is None:
            return None
        if not verify_visual_packet(directory)["integrity_passed"]:
            return None
        path = directory / filename
        if path.is_symlink() or not path.is_file():
            return None
        packet = parse_json((directory / "visual_manifest.json").read_text(encoding="utf-8"))
        key = next(key for key, (name, _) in ARTIFACT_FILES.items() if name == filename)
        if packet["artifacts"].get(key, {}).get("sha256") != sha256_file(path):
            return None
        return path.read_bytes(), media_type
