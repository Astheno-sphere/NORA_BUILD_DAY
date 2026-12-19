# System map — control plane and connected tools

The repository already had connectors, engines, ten solution modules, report gates,
a CLI and an MCP server. This layer wires them into one runnable system:

- `src/nbd/system.py` — tool catalog, architecture graph, workflow runner, snapshot
- `src/nbd/web.py` + `src/nbd/webui/` — local web console (`nbd serve`)
- `nbd system`, `nbd workflow`, `nbd serve` — CLI entry points

No new solver or data source lives in the system layer. The ledger in
[docs/LEDGER.md](LEDGER.md) is still the authority for what data is real.

## Connected flow

```text
                              browser console / CLI / MCP
                                         │
                                         ▼
                         system.py  catalog · workflow runner
                                         │
      ┌───────────────┬──────────────────┼───────────────────┬───────────────┐
      ▼               ▼                  ▼                   ▼               ▼
 L0 Sources      L1 Canonical        L2 Predict         L3 Simulate     L4 Optimise
 9 connectors     schemas, cache      baseline, GBM,     ensemble CRN,   HiGHS LP/MILP,
 live/cache/     circuit breaker,    conformal band,    weather years,  OR-Tools CVRP,
 synthetic       contracts           anomaly scores     weather windows regret ladder
      │               │                  │                   │               │
      └───────────────┴──────────────────┴───────────────────┴───────┬───────┘
                                                                      ▼
                                                              L5 Gates G0-G6
                                                      Decision Card · Report · brief
                                                                      │
                                                                      ▼
                                                              L6 Deliver
                                              out/system/<run_id>/ · MCP · CLI · web
```

Counts from `system.health()`: **56 wired tools**, **54 ready without extra keys**
(2 connectors need optional keys), **7 layers**, **10 decision workflows**, **9 data
sources**, **31 MCP tools**.

## Layer and tool counts

| Layer | Tools | Ready | What is wired |
|---|---|---:|---|
| L0 Sources | 9 | 7 | prices, Frost, PVGIS, NVDB, traffic points, traffic volumes, Brreg, AIS, Entur |
| L1 Canonical | 8 | 8 | cached HTTP, circuit breaker, temperature + price Pandera schemas, problem contracts, connector data contracts, timestamped Parquet cache, drift alerts |
| L2 Predict | 5 | 5 | seasonal-naive baseline, gradient-boosted forecast, conformal band, rolling z, IsolationForest |
| L3 Simulate | 4 | 4 | Monte Carlo ensemble with common random numbers, synthetic weather years, weather windows, PSV wave bands |
| L4 Optimise | 10 | 10 | battery LP, knapsack MILP, speed LP, CVRP routing, regret ladder, crossing probability, split-half verdict, break-even surface, last-winter backtests, movement metrics |
| L5 Gates | 7 | 7 | Decision Card, seven-gate report, deterministic evals grader, offline brief renderer, follow-up, CI eval gate, decision ledger |
| L6 Deliver | 13 | 13 | ten `solve_*` workflows, CLI, MCP server, web console |

The only two tools in `needs_key` state are `get_temperature` (`FROST_CLIENT_ID`) and
`get_ais_positions` (`BW_CLIENT_ID`, `BW_CLIENT_SECRET`). They stay wired and fall back
to labelled synthetic data when keys are absent.

## Data inputs and provenance

Every solution records one labelled entry per input in `Result.data_inputs`
(`src/nbd/provenance.py`). Each entry has `key`, `label`, `level`, `source`, `rows` and
`note`. Levels are `live`, `cache` or `synthetic`. The run-level `data_level` is:

- `live`: every input came live in this process
- `cache`: every input came live or from disk cache, with at least one cache read
- `synthetic`: no input is live or cached
- `mixed`: at least one live/cache input sits next to a synthetic or labelled input

`data_source` stays a short `key:level` string (for example
`pv:cache prices:cache load:synthetic`) for compatibility with older readers.
`report.json` carries the same `data_inputs` list, and `brief.html` renders a
**Data inputs** table before the numbers.

| Workflow | Live or cached input (source) | Synthetic fallback input |
|---|---|---|
| fusen | PVGIS hourly PV (`pv_production`), day-ahead prices (`spot_prices`) | Building load |
| fusen_install | None: no site, BOM or video source | Sites, waste streams, coded movement, sensor check and costs |
| glitre | Frost temperature (`temperature`, needs key or cache), day-ahead prices | Feeder load |
| glitre_choices | Frost temperature (Drammen, week 2026-01-12) and day-ahead prices for 2026-01-12..18 | Load scenarios and cost assumptions |
| vegvesen | NVDB 570 accidents and speed limits; NVDB 540 traffic volumes (AADT) joined per road and stretch (`nvdb_objects`) | Length, curvature, tunnel, ice days and measure costs |
| vegvesen_winter | Trafikkdata point locations near Molde (`traffic_points`, county 15); with `--osm`, OSM graph edges (`osm_graph`, `cache`) | Segment lengths and priority; with `--osm`, priority from highway class |
| statsbygg | Mean day-ahead price over 14 days (`spot_prices`) | Building portfolio |
| siemens | None: no matching open source | Machine sensor history |
| grieg | AIS median speed (`barentswatch_ais`, needs keys or AIS cache) | Voyage legs and fuel curve |
| grieg_offshore | AIS median speed (`barentswatch_ais`, needs keys or AIS cache) | Wave scenarios and voyage model |

How data moves:

- `core.http.get_json` tries live first (unless `NBD_OFFLINE=1`), then the disk cache,
  then returns control to the connector for the seeded synthetic fallback. Live payloads
  are memoised for 300 s per process, so one workflow run plus its three sensitivity
  points does not refetch the same endpoint.
- `temperature` also reads a cached Frost response when offline or when no key is set.
  `barentswatch_ais` writes a normalized `barentswatch_ais_latest.json` cache on a live
  pull and reads it offline.
- `nbd prefetch` warms both the default connector calls and the exact workflow windows
  (`WORKFLOW_WARM` in `cli.py`), so an offline run gets cached data instead of fallback.
- `pv_production` floors timestamps in UTC before converting to `Europe/Oslo`, so the
  autumn DST fold no longer breaks live PVGIS parsing.
- The NVDB connector returns capped municipal extracts for Molde: 500 accidents
  (type 570, current sample covers 1996-2006, KPI uses the last 5 years of that
  extract) and traffic volumes (type 540, ÅDT total per road stretch). Each 540
  object is flattened per road stretch, then matched to accident cells by road number,
  stretch (`Historisk hp` to `Strekning`) and metre interval. The run labels accidents
  and speed limits with the 570 source, `traffic_volume` with the 540 source, and
  length, curvature, ice days and measure costs as synthetic assumptions. If 540 is
  unavailable or matches no cell, AADT falls back to a seeded synthetic value and is
  labelled `traffic_volume:synthetic`. When 540 is present, unmatched cells use the
  median matched 540 AADT and the note reports coverage.
- The OSM slice (`src/nbd/osm/`) reads a dated Overpass extract or a Geofabrik PBF
  and builds a graph for Molde (7,530 edges, graph hash `11f541bc…`). The ferry wait
  joins the next Entur departure for Molde ferjekai after quay arrival, or uses a
  labelled `interval / 2` fallback. `nbd workflow vegvesen_winter --osm` runs the trial
  workflow on 45 OSM edge midpoints with the graph as a `cache` input; the flag is
  off by default.

## Data contracts, timestamped cache and drift alerts

Flow: `connector -> Pandera contract -> timestamped Parquet -> label -> drift alert`.

- `src/nbd/contracts.py` wraps every public connector in `connectors/live.py`.
  Each frame must pass its Pandera contract or raise `ContractError` (and record a
  `violation` event). A valid frame is written to a UTC-timestamped Parquet snapshot
  under `.cache/contracts/frames/<contract>/` and listed in `.cache/contracts/manifest.json`
  with source, rows, timestamp and schema fingerprint.
- Schema drift compares column names and type families against the last accepted schema.
  Added or removed columns and type changes append a `drift` event to
  `.cache/contracts/drift.json`; the frame is still validated and stored.
- Labels are never changed here. The connector's `live` / `cache` / `synthetic` value
  flows through unchanged to provenance, reports and briefs.
- `nbd contracts [--json]` prints the manifest, snapshot counts and recent drift alerts.
  `contracts.load_latest_frame(contract)` reads the newest Parquet snapshot.

## Last-winter backtests and CI eval gate

`src/nbd/backtest.py` runs one seeded synthetic winter benchmark (2025-12-01,
14-day windows or winter-week scenarios) for all ten workflows. Each record
carries baseline, chosen, oracle, regret, regret reference and calibration.
The output is labelled `synthetic`: it is a method check, not company evidence.

- `.venv/bin/python -m evals.backtest` (also `nbd backtest`) runs the gate, checks thresholds in
  `src/nbd/data/backtest_gold.json` and writes `out/evals/backtest.json`,
  `out/evals/backtest.md` and one `backtest_<workflow>.json` per workflow.
- CI runs the gate on Python 3.11, 3.12 and 3.13. It fails on a missing workflow,
  non-finite value, negative or too-high regret, or calibration outside its band.
- Definitions and the current offline table: [docs/BACKTEST.md](BACKTEST.md).

## Decision return path

`src/nbd/decisions.py` closes the loop after a meeting. A decision can cite only a
run with `all_passed` true. `nbd decision record` stores run_id, choice, owner,
review date and the expected primary KPI. `nbd decision outcome` records the real
value and computes measured regret against a counterfactual when supplied, or
against the plan forecast otherwise. `nbd decision list [--status open|reviewed]`
shows the ledger. The ledger lives in `out/decisions/ledger.json` and never changes
run provenance or gate state.

## What one workflow run does

`system.run_workflow(demo)` runs the same engine through every layer:

1. Loads the workflow's YAML contract from `problems/*.yaml` and calls `solve_<demo>()`.
2. Reads per-input provenance from `Result.data_inputs` and compiles a `DecisionCard`
   from the contract and the result (verb, owner, baseline, objective, pilot).
3. Runs a small sensitivity grid for that workflow (`SURFACES` in `system.py`).
4. Populates gates G0–G6 from evidence, then calls `Report.build()`.
5. If every gate passes: writes `report.json`, `brief.html`, `result.json`, `result.csv`,
   `card.json` and `workflow.json` under `out/system/<run_id>/`.
   If any gate fails: writes no report and no brief; the run is reported as refused.
6. Lists the run in `list_runs()` and in the console. Refused runs show only their gate
   evidence, not table-ready KPIs.

### Gates as implemented

| Gate | Pass condition in the workflow runner |
|---|---|
| G0_card | `DecisionCard.violations()` is empty: valid verb, baseline, direction, unit. |
| G1_baseline | The approach starts with a stated baseline and the result has at least two KPIs. |
| G2_feasibility | All KPIs finite, table non-empty, internal invariants hold (SOC violations = 0, CI bounds ordered, win share in [0, 1]). |
| G3_closed_loop | If closed-loop KPIs exist, oracle/model/naive and CI bounds hold. An approach that claims closed loop without ladder KPIs fails. Method demos with no closed-loop claim pass with that limit stated. |
| G4_provenance | `data_source` is non-empty and every KPI is tagged with `data_source`, the solution module and the run id. The detail also reports how many inputs were live or cached; this adds evidence without changing the pass condition. |
| G5_offline | Wall time under 60 s; the brief is self-contained and references no external URL. |
| G6_straddle | The workflow's sensitivity surface has at least two distinct outcomes. A constant surface fails. |

### Sensitivity surfaces (G6)

The grid is a real re-run, not a chart of existing KPIs. It is local sensitivity evidence,
not a company break-even result.

| Workflow | Varied input | Outcome | Grid |
|---|---|---|---|
| fusen | battery size `cap_kwh` | annual saving | 200, 400, 800 kWh |
| fusen_install | worker gain-share `incentive_share` | net benefit | 0, 0.2, 0.4 |
| glitre | `feeder_limit_kw` | energy still over limit | 900, 1200, 1500 kW |
| glitre_choices | `reinforce_mnok` | cheapest option (winner) | 8, 14, 24 MNOK |
| vegvesen | `budget_mnok` | avoided accidents | 20, 60, 120 MNOK |
| vegvesen_winter | `n_trucks` (short solver limits) | km saved | 3, 5, 7 trucks |
| statsbygg | `budget_mnok` | energy saved | 40, 120, 200 MNOK |
| siemens | data draw `seed` | ML lead time | seeds 6, 7, 8 |
| grieg | `slack_h` | fuel saved | 2, 6, 10 h |
| grieg_offshore | `n_winters` | fuel saved per voyage | 40, 80, 120 winters |

`vegvesen_winter` accepts `fast=True` only to shorten solver limits for these preview
sweeps; the default demo limits are unchanged.

## CLI

```bash
nbd system                     # layers, ready counts, source and workflow list
nbd system --json              # full snapshot as JSON
nbd workflow fusen             # one gated run -> out/system/<run_id>/
nbd workflow all               # all ten; exit 1 if any gate refuses
nbd workflow glitre --json     # run record as JSON
nbd contracts [--json]         # data contracts, Parquet snapshots, drift alerts
nbd backtest [--json]          # last-winter regret and calibration eval gate
nbd decision list              # decision ledger
nbd decision record --run RUN --choice "..." --owner "..." --review-date 2027-03-01
nbd decision outcome DECISION_ID --observed 150000 --counterfactual 140000
nbd prefetch                   # warm every connector plus exact workflow data windows
nbd serve                      # console on http://127.0.0.1:3000
nbd serve --host 0.0.0.0 --port 3000
```

`nbd workflow` exits non-zero when any run is refused, so CI can use it as a gate.

## MCP run gateway

`nbd-mcp` exposes 37 tools over stdio. Five tools wrap the gated runner:
`run_workflow(demo, params)`, `get_run(run_id)`, `list_runs(limit)`,
`compare_runs(run_id_a, run_id_b)` and `explain_kpi(run_id, kpi)`.
Each returns `run_id` and provenance (`data_level`, `data_source`, `data_inputs`).
A refused run returns no KPI numbers. `compare_runs` compares only two gated runs
of the same workflow. The ten `solve_<name>` tools call `system.run_workflow`
too, so agent answers can cite a stored run. The other data and solver tools
remain direct helpers.

## Web console and API

The console is served by Python's standard-library HTTP server; no web framework was
added. It reads the same `system.snapshot()` and calls the same `run_workflow()`.

| Route | Method | Purpose |
|---|---|---|
| `/` | GET | Console page (HTML/CSS/JS from `src/nbd/webui/`) |
| `/api/system` | GET | Health, layers, edges, 56 tools, sources, demos, recent runs, latest run |
| `/api/health` | GET | Quick counts |
| `/api/runs` | GET | Recent run summaries |
| `/api/runs/<run_id>` | GET | One full run record |
| `/api/run` | POST | `{"demo": "<id>"}` or `{"demo": "all"}` |
| `/api/probe` | POST | Run all eight live probes |
| `/artifacts/<run_id>/<file>` | GET | Serve `result.csv`, `report.json`, `brief.html`, etc. |
| `/architecture` | GET | Existing offline Archify diagram (`docs/architecture.html`) |
| `/assets/<file>` | GET | Brand marks for the page |

The server binds `127.0.0.1` by default. Use `--host 0.0.0.0` only for a VM preview.
Artifact paths are checked to stay inside `out/system/<run_id>/`.

## Files

| File | Role |
|---|---|
| `src/nbd/system.py` | Catalog, architecture graph, contract loading, sensitivity sweeps, gate population, artifact writing, run history |
| `src/nbd/contracts.py` | Pandera contracts for every connector, timestamped Parquet snapshots, manifest, drift alerts |
| `src/nbd/backtest.py` | Last-winter backtests for all ten workflows, regret and calibration records, report writer |
| `src/nbd/engines/motion.py` | Movement codebook, motion waste share, handling dose, rater reliability, sensor agreement |
| `src/nbd/solutions/fusen_install.py` | FUSen installation waste, motion and research pack workflow |
| `docs/FUSEN-INSTALL.md` | FUSen metadata, capabilities, battery and installation workflow descriptions, measurements, incentives, ethics and study protocol |
| `tests/test_fusen_install.py` | Motion metrics, reliability, gain-share guardrail and workflow gates |
| `src/nbd/backtest_gate.py` | CI eval gate thresholds and pass/fail checks |
| `src/nbd/decisions.py` | Decision ledger: gated choice, owner, review date, outcome and measured regret |
| `src/nbd/data/backtest_gold.json` | Eval gate thresholds for the seeded synthetic winter benchmark |
| `docs/BACKTEST.md` | Backtest definitions and current offline results |
| `src/nbd/provenance.py` | Per-input labels, overall level and legacy `data_source` parsing |
| `src/nbd/cli.py` | CLI including `prefetch` and the exact workflow data windows |
| `src/nbd/connectors/live.py` | Live/cache connectors, PVGIS DST fix, Frost and AIS cache reads |
| `src/nbd/mcp_server.py` | MCP gateway: data and solver tools, five gated run tools, gated `solve_<name>` |
| `src/nbd/osm/` | OSM slice: extract, PBF ingest, graph and routing, timetable join, fjord mask, twin orchestration, renderer, CLI |
| `docs/OSM-TWIN.md` | Molde slice plan, provenance, checks and open gaps |
| `src/nbd/web.py` | HTTP handler, JSON API, static and artifact serving |
| `src/nbd/webui/index.html` | Console structure |
| `src/nbd/webui/app.css` | Console styling |
| `src/nbd/webui/app.js` | Rendering, workflow runs, selection, probes, inspector |
| `tests/test_system.py` | Catalog, gated artifacts, MCP run citations and refusals, HTTP API + artifact serving |
| `tests/test_osm_twin.py` | OSM slice checks: extraction, routing, plates, PBF hash, timetable join, fjord mask, OSM workflow |
| `docs/ROADMAP.md` | Five loops, tiered task list and success criteria |
| `tests/test_data_wiring.py` | Cached connector inputs, per-input labels, AIS/Frost caches, PVGIS DST fold |
| `out/system/<run_id>/` | Generated run folders (gitignored) |

## Honesty boundaries

- The console labels every run and every input from the solution's own provenance
  (`live`, `cache`, `synthetic`; run level can also be `mixed`). It does not upgrade labels.
- Only gated runs show KPIs, surfaces and brief links. Refused runs show gate failures only.
- The brief is still rendered from `report.json` entries and `data_inputs` only; the
  console adds no new number path.
- A real or cached input does not make the whole model real: outputs remain method demos
  until company meter, historian, vessel and cost data replace the synthetic inputs.
- Sensitivity grids are local re-runs. They prove the gate straddles; they are not a
  claim about a company's real break-even point.
- `out/system/` is generated and ignored by git. The live data ledger lives in
  [docs/LEDGER.md](LEDGER.md) and is updated with each data-source change.
