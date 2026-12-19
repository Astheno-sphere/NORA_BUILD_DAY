# Resume state

Update this at the end of every session so work restarts where it stopped.

## Done
v0 (2026-12-03, PR #1)
- [x] Environment, connectors with live -> cache -> synthetic fallback, engines, six demos, MCP, CLI, tests

v1 (2026-12-03, branch build/v1)
- [x] Borrowed from offshore_simulations@0ef8c0d: PSV bands, BarentsWatch, Entur, AIS (src/nbd/vendor/offsim)
- [x] Engines: ensemble (Monte Carlo, common random numbers, paired bootstrap CI), routing (OR-Tools CVRP
      + NN/2-opt fallback), weather (synthetic Hs, weather windows, wait-for-window)
- [x] Solutions: glitre_choices, vegvesen_winter (min-km and priority-first plans), grieg_offshore
- [x] Company database `src/nbd/data/companies.yaml` (facts with sources, hypotheses, questions) + Brønnøysund
      enrich into companies_registry.json; `nbd companies`
- [x] Connectors: brreg_lookup, barentswatch_ais, entur_departures; probes for 8 sources; `nbd probe`
- [x] MCP: 25 tools. CLI: demo, companies, probe, prefetch, sources, pull-data
- [x] GitHub: ci, fetch-data (release data-latest), live-check, dependabot, CODEOWNERS, templates, CLAUDE.md, AGENTS.md
- [x] Logo: assets/logo.svg/png, assets/mark.svg/png
- [x] 17 tests passing

v2 control plane (2026-12-15)
- [x] `system.py`: 48-tool catalog across L0-L6, architecture edges, gated workflow runner, snapshot and run history
- [x] `web.py` + `webui/`: `nbd serve` console with architecture, tool catalog, workflow runs, sensitivity surfaces, artifacts and live probes
- [x] CLI: `nbd system`, `nbd workflow [names] [--json]`, `nbd serve`
- [x] 9/9 workflows pass G0-G6 and write `out/system/<run_id>/` (report, brief, card, result CSV/JSON, workflow JSON)
- [x] `tests/test_system.py`: catalog, gated artifacts, unknown-demo refusal, HTTP API + artifact serving; 54 tests total
- [x] Live probe 2026-12-15: prices, PVGIS, NVDB, Trafikkdata, Brreg OK; Frost, Entur, BarentsWatch skipped (optional keys unset)
- [x] `docs/SYSTEM.md`: connections, gate rules, sensitivity grids, HTTP API, file map

v2.1 connector data in workflows (2026-12-15)
- [x] `provenance.py`: per-input live/cache/synthetic labels, run level live/cache/synthetic/mixed, legacy parser
- [x] Data wired where matching connectors exist: fusen PVGIS + prices; glitre Frost + prices; glitre_choices prices;
      vegvesen NVDB 570 accidents/speed/AADT; vegvesen_winter Trafikkdata point locations; statsbygg prices;
      grieg + grieg_offshore AIS speed (when keys or AIS cache exist); siemens stays synthetic (no matching source)
- [x] `report.json`, `brief.html`, workflow record and console inspector show a Data inputs table with per-input labels
- [x] Offline fallback kept: empty cache gives all-synthetic labels; gates G0-G6 conditions unchanged (G4 detail shows real-input count)
- [x] Connector fixes: PVGIS UTC floor across autumn DST fold; Frost cache read offline/no-key; AIS normalized cache;
      short in-process live memo stops duplicate fetches during sensitivity sweeps
- [x] `nbd prefetch` warms exact workflow windows (`WORKFLOW_WARM` in `cli.py`)
- [x] Verified live 2026-12-15: all 9 workflows pass 7/7 with 6 mixed labels; warm-cache offline all 9 pass 7/7
      with 6 cached-label runs; empty-cache offline all 9 pass 7/7 all-synthetic
- [x] `tests/test_data_wiring.py`: cached inputs into fusen, AIS cache into grieg workflows, Frost cache into glitre,
      PVGIS DST parsing; test suite now 58 tests

v2.2 Vegvesen traffic volumes (2026-12-15)
- [x] `nvdb_objects` flattens road location per vegsystemreference (`Vegkategori`, `Vegnummer`, `Strekning`,
      `Delstrekning`, `Fra meter`, `Til meter`, `Lengde`, `Kortform`); type 540 fallback returns shaped `synthetic.traffic_volumes()`
- [x] `vegvesen` joins NVDB 540 traffic volumes to NVDB 570 accident cells by road number, stretch and metre interval;
      `traffic_volume` is a separate input labelled live/cache/synthetic; unmatched 540 cells fill with matched median;
      missing/unmatched 540 falls back to seeded synthetic AADT
- [x] `nbd prefetch` warms the Molde 540 extract; `p_nvdb` probes types 570 and 540
- [x] `tests/test_data_wiring.py`: 540+570 cached join and 540-missing synthetic fallback tests added; test suite now 60 tests
- [x] Docs updated: `README.md`, `docs/SYSTEM.md`, `docs/LEDGER.md`

v2.3 roadmap and MCP run gateway (2026-12-15)
- [x] `docs/ROADMAP.md`: diagnosis, five loops, per-company live feeds, ordered Freebuff task list, success criteria, parking lot
- [x] MCP gateway: `run_workflow`, `get_run`, `list_runs`, `compare_runs`, `explain_kpi` return `run_id` + provenance;
      refused runs return no KPI numbers; compare is limited to two gated runs of the same workflow;
      `solve_<name>` now calls the gated `system.run_workflow`; MCP tools 25 -> 30
- [x] `workflow.json` KPI rows carry `run_id`; run summaries carry `data_source`, `data_inputs`, `refused`
- [x] `tests/test_system.py`: cited MCP run test and uncited/refused number test; suite 60 -> 62 tests
- [x] Docs updated: `README.md`, `docs/SYSTEM.md`, `docs/LEDGER.md`, `docs/TOOLS.md`, `ARCHITECTURE.md`,
      `docs/HOW-IT-WORKS.md`, `docs/architecture-candidate.json`
- [ ] Generated architecture assets (`docs/architecture.html`, `assets/arch-dark.svg`, `assets/arch-light.svg`)
      still show 25 tools; regenerate with Archify after the event
- [x] Reviewed commit `042ea26` (NVDB 540/570 join): join key, labels, median fill, synthetic fallback and tests are sound;
      CI on `042ea26` is 6/6 success on Python 3.11, 3.12, 3.13
- [x] Offline rehearsal 2026-12-15: 62 tests pass; `NBD_OFFLINE=1 nbd demo all` exits 0;
      `NBD_OFFLINE=1 nbd workflow all` runs all 9 workflows with 7/7 gates (6 mixed, 3 synthetic on workspace cache)
- [ ] Hourly traffic: parked. `traffic_hourly` connector exists, but it has no synthetic fallback, no workflow join
      and no fallback test. Add after the event.
- [ ] OSM road graph: parked for pilot tier.

v2.4 data, eval and decision loops (2026-12-15, branch build/loops)
- [x] `contracts.py`: Pandera contracts for every connector output; connector wrappers validate and write
      UTC-timestamped Parquet snapshots under `.cache/contracts/frames/<contract>/` with a manifest; schema
      drift compares column names and type families and records events; `nbd contracts [--json]` CLI
- [x] `pyproject.toml`: added `pyarrow>=14` for Parquet snapshots
- [x] `backtest.py`: last-winter benchmark (2025-12-01, seeded synthetic) for all 9 workflows; publishes
      baseline, chosen, oracle, regret with reference and calibration per workflow; `docs/BACKTEST.md`
- [x] `backtest_gate.py` + `src/nbd/data/backtest_gold.json`: CI eval gate thresholds; `.venv/bin/python -m evals.backtest`
      and `nbd backtest` write `out/evals/backtest.json`, `backtest.md` and one file per workflow; CI runs the gate
- [x] `decisions.py`: decision ledger stores gated run, choice, owner, review date, expected KPI, real outcome
      and measured regret (counterfactual or plan forecast); `nbd decision list|record|outcome` CLI
- [x] Tests: `tests/test_contracts.py`, `tests/test_backtest.py`, `tests/test_decisions.py`; suite 62 -> 72 tests
- [x] Offline checks 2026-12-15: 72 tests pass; `NBD_OFFLINE=1 nbd demo all` exit 0;
      `NBD_OFFLINE=1 nbd workflow all` 9/9 with 7/7 gates; `.venv/bin/python -m evals.backtest` exit 0;
      `nbd backtest` prints 9/9 calibration ok; decision record/outcome/list CLI verified
- [x] Docs updated: `README.md`, `docs/SYSTEM.md`, `docs/BACKTEST.md`, `docs/LEDGER.md`, `docs/ROADMAP.md`, `STATE.md`
- [x] BarentsWatch AIS API check 2026-12-15: added `docs/BARENTSWATCH-AIS.md` with verified auth, live and
      historic paths, fields, coverage and licence; live endpoints return 401 without a token and the token
      endpoint returns 400 `invalid_client` for dummy credentials; the vendored historic path
      `/v1/historic/mmsiAisPositions/...` returns 404, the OpenAPI path is
      `/v1/historic/tracks/{mmsi}/{fromDate}/{toDate}`; no live AIS pull because BW keys are unset

v2.5 open cases (2026-12-15, branch build/open-cases)
- [x] `nbd pull-data`: strip leading `./` from tar member names before the `cache/` and `registry/`
      filters; release tarballs now restore cache files and the company registry locally; test in `tests/test_cli.py`
- [x] `glitre_choices`: winter temperature shape comes from a real Frost week (Drammen, 2026-01-12)
      when live or cached, with the per-scenario cold shift kept; falls back to seeded synthetic weather;
      `nbd prefetch` warms the exact Frost window; labels and ledger updated; test in `tests/test_data_wiring.py`
- [x] Frost config strips whitespace from `FROST_CLIENT_ID` and `FROST_CLIENT_SECRET` values
- [x] BarentsWatch AIS is live on GitHub Actions (`fetch-data` 2026-12-15: 4008 latest positions);
      Frost still returns HTTP 401 in live-check (issue #33 open); `docs/BARENTSWATCH-AIS.md` added
- [x] Test suite 74 tests pass offline; `NBD_OFFLINE=1 nbd workflow all` passes 9/9 with 7/7 gates

## Not yet verified
- [ ] Frost live and BarentsWatch AIS live: secrets not set here; both were tested through seeded cache files.
- [ ] Entur and Brreg connectors are live but no workflow uses them yet (no matching input need).
- [ ] FUSen installation workflow is synthetic-only: no site records, BOM, waste logs, video or pose data yet.
- [ ] Company data that needs internal exports remains synthetic: building load, AMS/SCADA, historian sensors,
      noon reports, measure catalogue, road graph, NORA3 wave hindcast.
- [ ] Glitre, Statsbygg, Siemens, Grieg facts blocks are empty: fill with sourced facts.

## Next
- [ ] Open PR for `build/loops` (data contracts, backtests, eval gate, decision ledger); merge after CI is green
- [ ] Run fetch-data once, `nbd pull-data` here and rerun workflows on the pulled cache
- [ ] Pilot tier (see `docs/ROADMAP.md`): set Frost and BarentsWatch AIS keys, replace synthetic winter
      backtests with real winter data, start one company pilot
- [ ] Vegvesen: real road graph (offsim roads layer); hourly traffic after fallback and label tests
- [ ] OSM twin: PBF ingest with graph hash check, Entur ferry timetable join, real water mask, trial
      `vegvesen_winter` integration without changing gates; see `docs/OSM-TWIN.md`
- [ ] Grieg offshore: NORA3 Hs at real installations via fetch-data; fuel curve from AIS speeds
- [ ] Glitre choices: real KILE rates and SINTEF reinforcement cost ranges
- [ ] One-page PDF per company (logo palette), printed for the tables
- [ ] Production tier only when a company pays: database, queue, auth, audit, observability, HTTP MCP

v2.8 FUSen installation waste, motion and research pack (2026-12-16, branch build/fusen-install)
- [x] `engines/motion.py`: 11-code movement codebook (value-added, necessary, waste), motion metrics
      (waste share, awkward share, handling dose per panel, hand travel), Cohen kappa, ICC(2,1) and
      sensor agreement (bias, MAE, RMSE, relative MAE, correlation)
- [x] `synthetic.py`: seeded installation sites, waste streams (kg, NOK, cause) and two-rater motion
      samples with a simulated sensor travel check; all labelled synthetic
- [x] `solutions/fusen_install.py` + `problems/fusen-install-01.yaml`: baseline waste and movement,
      knapsack measure portfolio under budget, team gain-share with quality guardrail, no causal
      claim for incentives; workflow `fusen_install` passes 7/7 gates offline and has 25 KPIs
- [x] `docs/FUSEN-INSTALL.md`: parameters, three measurement tiers, metric definitions, co-design,
      knowledge capture, ethics (Sikt/DPIA), study design, bias controls and research outputs
- [x] Registration: solutions list, `DEMO_META`, `SURFACES` (incentive share vs net benefit),
      motion metric catalog tool, 10 workflows and 31 MCP tools; backtest added with gold gate
- [x] Checks: 106 tests pass offline (including 4 salting baseline tests from main); `NBD_OFFLINE=1 nbd demo all` exits 0; `nbd workflow all` passes 10/10 with 7/7 gates; backtest gate passes (fusen_install regret 3315.9 NOK, saving ratio 0.930)
- [x] Docs updated: README, SYSTEM, LEDGER, ROADMAP, BACKTEST, STATE

v2.9 FUSen presentation metadata (2026-12-16, branch build/fusen-install)
- [x] `docs/FUSEN-INSTALL.md`: metadata table, capability table, both FUSen workflow descriptions, table demo commands
- [x] `companies.yaml` FUSen profile: description, status, capabilities, pilot, updated hypotheses and questions
- [x] `system.py` + FUSen contracts: descriptions, capability tags, corrected battery KPIs/options, short label `FUSen battery`
- [x] Console: demo cards show workflow description; preview shows description and capability chips
- [x] `docs/PLAYBOOK.md`, `README.md`, `docs/SYSTEM.md`: FUSen table links and questions cover both workflows
- [x] Focused checks: 33 tests pass; `nbd workflow fusen fusen_install` passes 7/7 gates each; `nbd companies fusen` exposes metadata
- [x] GitHub upload complete on `build/fusen-install` after GitHub write access returned
- [ ] Open PR to `main` and wait for CI green

v2.5 keyless connectors (2026-12-15, working tree, not yet pushed)
- [x] SSB PxWeb 07459 population, Kartverket/Geonorge stedsnavn + adresser, and MET
      Norway Locationforecast wired keyless: live -> cache -> synthetic labels,
      Pandera contracts, Parquet snapshots, probes (`ssb`, `kartverket`,
      `met_locationforecast`); verified live 2026-12-15 (Molde population 33291,
      place/address hits, 86 forecast steps)
- [x] `tests/test_keyless_connectors.py`: contract shapes, violation, offline
      synthetic labelling, cached-payload parsing, probe registration; no live
      network in tests
- [ ] Push/PR for v2.5 after review; wire into workflows only where an input
      need exists (population/place/forecast are reference inputs today)

v2.6 OSM twin slice S1 (2026-12-15, branch build/osm-twin)
- [x] `docs/OSM-TWIN.md`: Molde slice results, data contract, validation gates, ordered open gaps
      (PBF ingest, NVDB snap policy, Entur timetable, graph semantics, water mask, workflow integration)
- [x] Real Overpass extract cached from `overpass.openstreetmap.fr`: OSM snapshot `2026-12-15T15:13:23Z`,
      bbox `[6.93, 62.61, 7.38, 62.82]`, raw SHA256 `2038d413...`, 10.9 MB
- [x] `src/nbd/osm/`: `extract.py` (split graph, source labels, water/coast/places), `graph.py` (A*,
      haversine lengths, ferry wait, transient state), `render.py` (deterministic SVG plates),
      `twin.py` (slice manifest and GeoJSON), `cli.py` (`nbd osm fetch|slice`)
- [x] Molde slice: 7,530 edges, 6,789 nodes, graph hash `11f541bc...`; route 12.102 km
      (0.629 road + 11.472 ferry), 1.05 min drive + 15 min wait + 35 min ferry = 51.05 min;
      104 transient rows at 30 s; ferry closed scenario unreachable in extract
- [x] Plates: `out/osm/molde/route_plate.svg` and `out/osm/molde/transient_plate.svg` with local
      PNG previews in `out/osm/molde/` (not committed); palette, ODbL attribution, assumptions and hash visible
- [x] `tests/test_osm_twin.py`: 11 OSM tests for extraction, graph hash, Parquet round trip,
      oneway/closure, winter factor, transient wait phase, renderer determinism and attribution,
      endpoint snap helper, and end-to-end fixture slice
- [x] Checks: OSM tests pass; replay produces identical graph, state and SVG bytes
- [ ] Open: PBF ingest (naive pyosmium over 247 MB Vestlandet PBF exceeded 180 s), route p95 on county
      graph, real water mask, Entur ferry timetable, NVDB reference join, workflow integration

## v3 scientific execution and visual workbench (2026-12-18, review branch)

- [x] Issue #46: science kernel, capability discovery, winter evidence and workflow integrity.
- [x] Immutable manifest, strict canonical JSON, provenance metadata and output artifact hashes; publication record bound in the scientific packet. No operational approval. Authenticated review and raw input replay remain open.
- [x] 29 curated capabilities, 3 implemented read-only connectors and 6 additional MCP tools (36 total). Offline and fixture/protocol tests; live provider tests not attempted here.
- [x] Refused runs do not emit candidate artifacts; legacy refused artifacts blocked over HTTP; tampered summary, data provenance, science status and output bytes quarantined.
- [x] Winter synthetic salting scenario no longer claims verified savings; paired observed-study screen is review-only. Route checks require complete service, shift feasibility and truthful priority coverage. Original 260 km fixture explicitly abstains; separate 340 km benchmark preserves unchanged gate thresholds.
- [x] Glitre benchmark revised to prior-winter calibration and untouched holdout with daily causality. Empirical coverage is not physical or distribution-free certification.
- [x] Interactive capability search, evidence inspector, computed sensitivity comparison, explicit abstentions and winter test scenario selector. Updated README and Mermaid source architecture; older generated Archify graphics still represent prior design.
- [x] Focused science/Whisperer checks passed (59 and 32 overlapping tests), winter + Glitre + nine-workflow backtest gate passed (7 targeted tests), Node UI interaction tests passed (4). Browser smoke opt-in only; local browser binary missing.
- [ ] Full final suite and remote CI status must be checked on the exact branch head before merge. No field validation, no authenticated reviewer signatures, no commercial licence acquisition or live machinery integration.
- [ ] Next: archive raw inputs by content identity, implement approved RoadSurf/FMI simulation adapter, licence-aware isolated workers, actual domain validation and controlled measured-outcome learning. See docs/SCIENCE-UPGRADE.md and docs/SCIENCE-BENCHMARKS.md.
- [ ] GitHub repository descriptions/topics require an authenticated settings-write route; proposed metadata commands in docs/GITHUB-METADATA.md (not applied).

## v3.1 research OS control plane (2026-12-19, branch build/science-verified-visual-engine, PR #47)

- [x] `science/archive.py`: content-addressed evidence archive under `out/science/archive/sha256/`, E0-E5 tiers and `Claim` / `assess_claim`. Gated run packets archive provenance metadata by digest; `load_run` refuses a run when the archived blob is missing or tampered.
- [x] `control/`: seven worker manifests and promotion stages (`data/workers.yaml`; only `evidence-connectors` is exposed, none approved), bounded `JobStore` / `JobRunner` (`out/control/jobs.json`, max 200 records, 8 pending, 4 KiB params, one active job), append-only `EventLog` (`out/control/events.jsonl`).
- [x] `raven/`: six-question scientific critique of one stored run. Verdicts: refused, rejected, requires_independent_review, eligible_for_review. Never approves an operational decision.
- [x] Web: POST `/api/run` and `/api/probe` need `X-NORA-Token` when bound outside loopback (`NORA_CONTROL_TOKEN`); GET `/api/jobs`, `/api/jobs/<id>`, `/api/events`; runs and probes create job and event records; 409 on a concurrent run, 429 on the pending limit.
- [x] CLI: `nbd workers`, `nbd jobs list|show|run`, `nbd raven`. MCP stays at 37 tools after the FUSen union; RAVEN and control records are CLI/API surfaces.
- [x] `docs/RESEARCH-OS.md`: blueprint component map with implemented, partial and planned status, plus ordered next increments.
- [x] Merged branch state: 10 workflows and 37 MCP tools after the FUSen install union. G0-G6 gates unchanged.

## v3.2 visual engine first slice (2026-12-19, branch build/science-verified-visual-engine, PR #47)

- [x] `src/nbd/visual/`: strict `nbd.visual.scene.v1` contract from OSM twin output, deterministic palette SVG plate, GeoJSON for GIS and self-contained glTF 2.0 at Z=0 for 3D tools.
- [x] Scientific kernel binding: scene bytes become `Evidence`, outputs are `Artifact` hashes, `verify_experiment` blocks `scene_replay`, `independent_visual_review` and `metric_unit_review`, `EvidenceArchive` stores scene bytes and `Claim` caps derived OSM scenes at E2 and synthetic scenes at E1. `operational_approved` and `review_eligible` stay false.
- [x] `VisualStore`: writes `out/visual/<scene_id>/` (`scene.json`, `plate.svg`, `scene.gltf`, `scene.geojson`, `visual_manifest.json`); `verify()` rechecks file hashes, archive blob, kernel binding and claim; artifacts are gated by integrity.
- [x] CLI: `nbd visual render --osm DIR [--scene-id ID]`, `nbd visual list`, `nbd visual verify ID`. Web: GET `/api/visual/scenes`, GET manifest and artifacts, POST `/api/visual/render` under the mutation guard and `RUN_LOCK`; new bounded `visual_render` job kind with event records.
- [x] `Dockerfile` (multi-target `visual` and `api`, non-root, offline default) and `.dockerignore`; `docs/VISUAL-ENGINE.md` with contract, API, commands and boundaries.
- [x] `src/nbd/data/workers.yaml`: added `visual-engine` worker plan, stage discovered. Docker binary is not installed here, so the images were not built or run.
- [x] Checks 2026-12-19 offline: full test suite, `nbd demo all`, `evals.grade`, `evals.backtest` and MCP 37/37 all pass locally; focused visual tests pass (7 tests); compile check passes. Remote CI status on the pushed branch head is still pending.
- [ ] Next visual work: render a real OSM Molde slice and inspect the SVG/glTF in QGIS and Blender, add time-indexed frames, add MapPackage/PMTiles layers, and execute the container worker with timeout and read-only input.
