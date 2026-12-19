# NORA Research OS: blueprint to code

This page maps the architecture in the blueprint to what exists in this
repository today. A component is marked **implemented** only when code and
offline tests exist. **Partial** means part of the component exists. **Planned**
means it is a design only. A green test never proves field validity or
operational approval.

## Blueprint shape

```text
Research planner · RAVEN · Knowledge engine
                 ↓
Shared scientific kernel
 typed contracts · provenance · temporal state · experiments · validation · uncertainty
                 ↓
Logistics engine · Offshore engine · Spatial engine
                 ↓
Capability gateway (MCP · REST · Hops · workers)
                 ↓
Rhino · Grasshopper · AMPL · Blender · QGIS · open solvers
                 ↓
Persistent evidence infrastructure
 PostgreSQL/PostGIS · DuckDB · GeoParquet · immutable artifacts · model registry
```

NORA is the orchestration and evidence layer. Computational Logistics and
Offshore Simulations stay specialist engines. The shared scientific kernel is
meant to become one executable dependency, not three copies of a contract.

## Component status

| Blueprint component | Status | Where | Notes |
|---|---|---|---|
| Canonical JSON, manifest and artifact identity | Implemented | `src/nbd/science/__init__.py` | Strict JSON, SHA-256 evidence and artifact records, immutable `ExperimentManifest`, `ExperimentResult`, `VerificationReport` |
| Experiment verification gates | Implemented | `src/nbd/science/__init__.py`, `workflow.py` | Binds manifest, outputs and metadata; required independent checks stay blocked for legacy method demos |
| Content-addressed evidence archive | Implemented | `src/nbd/science/archive.py` | Raw bytes stored under `out/science/archive/sha256/`; blob is re-hashed on read; tampering refuses the run |
| Evidence hierarchy E0-E5 | Implemented | `src/nbd/science/archive.py` | Synthetic caps at E1, observed at E3, E4 needs an independent validation digest, E5 needs two observed sources |
| Claim-level evidence checks | Implemented | `src/nbd/science/archive.py` | `Claim` and `assess_claim` reject tiers not supported by declared evidence; a digest is a pointer, not authentication |
| Claim-level transformation graph | Planned | — | Claims bind to evidence names; full per-number lineage through every transformation is not built |
| Curated capability registry | Implemented | `src/nbd/capabilities/registry.py` | 29 entries with access, licence, documentation and limitations; catalogue entry is not permission or execution |
| Read-only evidence connectors | Implemented (fixture tested) | `src/nbd/capabilities/connectors.py` | MET Locationforecast, NVDB Les V4, Crossref; fixed origin, byte and time budgets, no synthetic fallback; live provider validation open |
| MCP gateway | Implemented | `src/nbd/mcp_server.py`, `capabilities/mcp_server.py` | One stdio gateway, 37 tools after the FUSen union; run tools cite `run_id`; refused runs return no numbers; read-only connector tools stay opt-in |
| Worker and runtime manifests | Implemented (plans only) | `src/nbd/control/workers.py`, `src/nbd/data/workers.yaml` | Seven worker definitions with isolation, network, licence, timeout and stage, including the visual engine container plan; only `evidence-connectors` is exposed, none approved |
| Capability promotion ladder | Implemented | `src/nbd/control/workers.py` | Stages: discovered, installed, exposed, integration_tested, scientifically_validated, production_approved; no automatic promotion |
| Bounded job records and runner | Implemented | `src/nbd/control/jobs.py` | File-backed jobs, one active job per runner, pending limit 8, bounded params; not a durable queue |
| Structured event log | Implemented | `src/nbd/control/events.py` | Append-only canonical JSONL with sequence and UTC time; diagnostic history, not evidence |
| Protected mutation plane | Implemented | `src/nbd/web.py` | POST routes refuse when bound outside loopback without the control credential; loopback dev stays open |
| Interactive control room | Partial | `src/nbd/webui/`, `web.py` | Capability search, evidence inspector, sensitivity compare, run inspector; jobs and events have API routes, not a full UI panel |
| RAVEN scientific critique | Implemented (rule based) | `src/nbd/raven/__init__.py` | Six fixed review questions over a stored run; never approves; cannot authenticate a reviewer |
| RAVEN as separate research agent | Planned | — | RAVEN is a review module here, not an external agent or RAG system |
| Knowledge engine and research memory | Planned | — | No persistent knowledge base, vector store or validated lesson promotion yet |
| Research planner (hypotheses and experiments) | Planned | — | No automated experiment planner; workflows are declared in `problems/*.yaml` |
| G0-G6 gates | Implemented | `src/nbd/system.py`, `src/nbd/report.py` | Unchanged thresholds; refused runs write no candidate artifacts and HTTP refuses legacy leaked files |
| Sensitivity analysis | Implemented (local) | `src/nbd/system.py` | Re-runs a small parameter grid; G6 straddle is local sensitivity, not global robustness |
| Backtests and regret | Implemented (synthetic) | `src/nbd/backtest.py`, `evals/` | Last-winter benchmark with CI thresholds; seeded synthetic method check |
| Decision ledger | Implemented | `src/nbd/decisions.py` | Gated choice, owner, review date, measured outcome and regret |
| Schema contracts and drift alerts | Implemented | `src/nbd/contracts.py` | Pandera contracts, timestamped Parquet snapshots, column/type drift events |
| Multidimensional drift monitoring | Partial | `src/nbd/contracts.py` | Schema drift only; statistical, concept, spatial, behavioural and decision drift are planned |
| OSM digital twin slice | Implemented (scenario) | `src/nbd/osm/` | Real Molde Overpass extract, graph hash, A* route, transient rows, deterministic SVG plates |
| Canonical world package / MapPackage convergence | Partial | `docs/MAP_PACKAGE.md`, `src/nbd/osm/` | Contract exists; one shared executable package across the three repositories is not built |
| Transient state model | Partial | `src/nbd/osm/graph.py`, `engines/ensemble.py` | Time-stepped OSM state and seeded ensembles exist; one shared event history across interacting processes is planned |
| Geospatial storage (PostGIS, GeoParquet, DuckDB spatial) | Planned | — | Parquet snapshots exist; PostGIS, GeoParquet and DuckDB spatial are not installed |
| Persistent evidence infrastructure (PostgreSQL, object storage, STAC, model registry) | Planned | — | Local files and the content-addressed archive only |
| Approval and promotion workflow | Partial | `science/workflow.py`, `control/workers.py` | Required independent checks block review; reviewer identity, signatures and model registry are planned |
| Recursive learning loop | Partial | `science/workflow.py` required checks; `offsim/doctor/lessons.py` upstream | Lessons and review gates exist; controlled promotion from measured outcomes is not built |
| Numerical solver worker (AMPL, HiGHS, SCIP, OR-Tools) | Partial | `engines/optimise.py`, `engines/routing.py`, `workers.yaml` | scipy HiGHS and OR-Tools run in-process; no isolated worker or licence-aware AMPL worker |
| RoadSurf / FMI physical salting adapter | Planned | — | Priority next integration; no RoadSurf runtime or calibration exists |
| Document pipeline (Docling, PaddleOCR, GROBID, OPA) | Planned | — | No regulatory model or 3,000-page extraction pipeline exists |
| Rhino / Grasshopper / Blender / QGIS / ParaView / Cesium workers | Planned | — | Worker manifests only; no external application round trip is verified |
| Keyless connectors beyond the existing nine | Partial | `src/nbd/connectors/live.py`, `capabilities/` | SSB, Kartverket, MET, NVDB, PVGIS, prices, Entur, Brreg, BarentsWatch exist in the decision engine; Kystverket AIS, Copernicus, NVE and Open-Meteo are registry candidates |
| Winter maintenance flagship slice | Partial | `src/nbd/solutions/vegvesen_winter.py`, `salting_baseline.py`, `science/` | Evidence-qualified run checks, abstention and route audits exist; real contract rules, measured service data and RoadSurf calibration are missing |
| Transferability to FUSen, Statsbygg, offshore | Partial | `src/nbd/solutions/`, `problems/` | Same runner and gates; the FUSen install workflow is merged into this branch; shared kernel reuse across repositories is not done |
| Security and auth on the public surface | Partial | `src/nbd/web.py`, `src/nbd/capabilities/connectors.py` | Mutation token guard, loopback default, bounded jobs, fixed-origin read-only connectors; no user auth, TLS or audit sink |
| Visual engine | Implemented (first slice) | `src/nbd/visual/`, `Dockerfile` | Strict scene contract, deterministic SVG plate, GeoJSON and glTF exchange, kernel packet and archive binding, CLI and HTTP routes; no WebGL/deck.gl, Cesium, real-time frames, terrain or verified QGIS/Blender round trip |
| Visual exchange and tooling | Implemented (formats only) | `src/nbd/visual/exchange.py`, `Dockerfile` | Deterministic GeoJSON and self-contained glTF 2.0 at Z=0; multi-target visual/API container recipe not built here |

## What this build adds on top of PR #47

- `science/archive.py`: content-addressed evidence archive, E0-E5 tiers and
  `Claim` / `assess_claim` checks. Workflow packets now archive input metadata
  and `load_run` refuses a run when the archived blob is missing or tampered.
- `control/`: worker manifests, promotion stages, bounded job store and runner,
  append-only event log. New CLI commands: `nbd workers`, `nbd jobs`, `nbd raven`.
- `raven/`: six-question scientific critique over one stored run, exposed by the
  Python API and the CLI command `nbd raven <run_id>`.
- `web.py`: POST `/api/run` and `/api/probe` require `X-NORA-Token` when bound
  outside loopback. New read routes `/api/jobs`, `/api/jobs/<id>`, `/api/events`.
  Runs create a job record and event trail.
- `visual/`: strict `nbd.visual.scene.v1` contract from OSM slice output,
  deterministic palette SVG plate, GeoJSON and glTF 2.0 exports, kernel packet
  with E1/E2 claim cap, content-addressed scene archive and integrity gate.
  New CLI `nbd visual render|list|verify`; HTTP routes under `/api/visual/`;
  bounded `visual_render` job kind; multi-target `Dockerfile` for visual worker
  and API server. No operational approval, no real-time digital twin and no
  claim above E2 without independent review. See `docs/VISUAL-ENGINE.md`.

## Ordered next increments

1. Raw input replay: archive each connector payload before transformation and
   make `raw_input_replay` check verify the archived bytes end to end.
2. RoadSurf/FMI adapter in an isolated Linux worker with a calibration fixture,
   an independent holdout and abstention when service evidence is absent.
3. Isolated worker execution: run each worker manifest in its own process or
   container with network and timeout enforcement, then run real round-trip tests.
4. One canonical MapPackage across NORA, Logistics and Offshore, with PostGIS and
   GeoParquet storage and a graph hash check.
5. Shared experiment manifest across the three repositories, one reference
   experiment (Molde multimodal logistics) reproducible from a clean environment.
6. RAVEN external review records with reviewer identity, signatures and a model
   registry; promotion only after held-out validation and human approval.
7. Transient state contract `S(t+dt) = F(S(t), A(t), W(t), theta)` with one shared
   event history and observation updates.
8. Visual engine next slice: run a real OSM slice through the container worker,
   verify QGIS/Blender import, add time-indexed frames from `twin_state.parquet`,
   then add MapPackage and PMTiles layers as presentation context.

## Hard boundaries

- No operational approval anywhere. `operational_approved` stays false.
- No field validation, company evidence or measured saving is claimed from
  synthetic or method-demo runs.
- Worker manifests are plans. A stage value does not prove software exists.
- The archive, job store and event log are local research infrastructure, not a
  distributed queue, write-once object store or security boundary.
- Licences, accounts and restricted data need separate approval. No agent gets
  arbitrary shell execution through MCP.
