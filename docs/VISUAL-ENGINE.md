# Visual engine: scientific scenes, kernel binding, API and containers

Status: first vertical slice on `build/science-verified-visual-engine` (PR #47).
This is a deterministic scientific visual engine. It is not a real-time twin,
a game engine, an operational display or an approved decision tool.

## What this slice does

1. Reads an OSM twin slice output folder (`manifest.json`, `route.json`,
   `route.geojson`, map context, optional `graph.parquet`).
2. Builds a strict, canonical `nbd.visual.scene.v1` scene with labelled source
   provenance, metrics, assumptions and limitations.
3. Renders a palette-compliant deterministic SVG plate.
4. Exports the same scene as GeoJSON for QGIS and as a self-contained glTF 2.0
   scene for Blender, Cesium or another 3D tool. glTF uses local metres at
   Z=0. No terrain or altitude claim is made.
5. Binds scene bytes and all exchange files to the shared science kernel:
   `ExperimentManifest`, `ExperimentResult`, `Artifact` hashes,
   `verify_experiment`, content-addressed `EvidenceArchive` and `Claim`
   evidence-tier assessment.
6. Writes `out/visual/<scene_id>/` and serves the scene through CLI and HTTP.

## File map

| File | Role |
|---|---|
| `src/nbd/visual/scene.py` | Strict scene contract, geometry types and OSM slice adapter |
| `src/nbd/visual/render.py` | Deterministic SVG plate renderer (no script or external resource) |
| `src/nbd/visual/exchange.py` | GeoJSON and glTF 2.0 exporters |
| `src/nbd/visual/packet.py` | Kernel manifest, artifact hashes, archive and claim assessment |
| `src/nbd/visual/store.py` | `out/visual/<scene_id>/` store, integrity recheck and artifact gate |
| `src/nbd/control/jobs.py` | Bounded `visual_render` job kind |
| `src/nbd/web.py` | Visual API routes |
| `src/nbd/cli.py` | `nbd visual render|list|verify` |
| `Dockerfile` | Multi-target image: `visual` worker and `api` server |
| `tests/test_visual_engine.py` | Offline tests for contract, exchange, kernel, CLI and API |

## Output contract

```text
out/visual/<scene_id>/
  scene.json             canonical scene contract
  plate.svg              deterministic visual plate
  scene.gltf             self-contained 3D exchange (local metres, Z=0)
  scene.geojson          GIS exchange
  visual_manifest.json   kernel packet, hashes, claim assessment and archive
out/science/archive/sha256/<prefix>/<digest>
                         content-addressed scene bytes
```

`visual_manifest.json` always keeps `operational_approved: false` and
`review_eligible: false`. Required checks `scene_replay`,
`independent_visual_review` and `metric_unit_review` stay blocked until real
review records exist. A derived OSM scene is claimed at E2 only. A synthetic
scene is capped at E1. The archive digest is a content pointer, not a
signature.

`VisualStore.read_artifact()` rechecks the packet and artifact hashes before
returning `plate.svg`, `scene.gltf`, `scene.geojson` or `scene.json`. The HTTP
artifact route uses this gate, so a tampered file returns 404.

## CLI

```bash
# Build a scene from an existing OSM twin slice folder
nbd visual render --osm out/osm/molde --scene-id molde-route

# List stored scenes
nbd visual list

# Recheck hashes, archive blob and kernel binding
nbd visual verify molde-route
```

Use `--json` on any command for machine-readable output.

## HTTP API

The API is served by `nbd serve` (loopback by default).

| Method | Route | Notes |
|---|---|---|
| GET | `/api/visual/scenes` | List stored scene summaries |
| GET | `/api/visual/scenes/<scene_id>` | Full `visual_manifest.json` |
| GET | `/api/visual/scenes/<scene_id>/plate.svg` | Verified SVG plate |
| GET | `/api/visual/scenes/<scene_id>/scene.gltf` | Verified glTF export |
| GET | `/api/visual/scenes/<scene_id>/scene.geojson` | Verified GeoJSON export |
| POST | `/api/visual/render` | `{"slice": "<osm slice name>", "scene_id": "optional-id"}` |

POST requires `X-NORA-Token` when the server is bound outside loopback, and it
runs as a bounded `visual_render` job with event records. The slice name is
restricted to `out/osm/<slice>`; arbitrary paths are refused. A failed
integrity check returns HTTP 422.

## Containers

Docker is not installed in this workspace, so image builds were not run here.
The recipe is a multi-target `Dockerfile` with two runnable images:

```bash
docker build --target visual -t nora-visual:local .
docker run --rm -v "$PWD/out:/data/out:ro" nora-visual:local visual list

docker build --target api -t nora-control:local .
docker run --rm -p 3000:3000 \
  -e NORA_CONTROL_TOKEN="$(openssl rand -hex 24)" \
  -v "$PWD/out:/data/out" nora-control:local
```

The visual worker defaults to `NBD_OFFLINE=1`, has no network step and runs as
uid 10001. The API server binds `0.0.0.0` inside the container, so mutations
need the control token. Mount a prepared `out/osm/<slice>` folder to render a
scene inside the container. Do not bake secrets into an image.

## Honest boundaries

- The SVG plate is a scenario view from declared geometry. It is not a
  measured trip, a field validation or company evidence.
- glTF is geometry exchange only. There is no terrain mesh, bathymetry,
  photoreal render or animation.
- No Blender, Rhino, QGIS or Cesium round trip is tested yet. The file formats
  are standard and deterministic, but external application import remains to
  be verified.
- No new MCP tools are added in this slice. MCP stays at 37 tools.
- G0-G6 gates are unchanged.

## Ordered next steps

1. Pull a real OSM slice into `out/osm/molde`, render one plate and inspect
   the SVG and glTF in QGIS/Blender. Record what renders correctly.
2. Add time-indexed scene frames from `twin_state.parquet` for transient
   visual playback, with the same kernel packet per frame.
3. Add a MapPackage layer reader so NORA, Logistics and Offshore consume one
   shared package and graph hash.
4. Add an isolated container worker stage: run `nbd visual render` in the
   container with a timeout, no network and a mounted read-only input.
5. Add PMTiles/OpenMapTiles basemap context as a labelled presentation layer,
   never as routing or terrain truth.
6. Add independent visual review records before any claim above E2.
