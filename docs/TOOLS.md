# Tool catalog — NORA Build Day

Tool and subtool map for the decision engine, modelled on the
offshore_simulations catalog (`docs/TOOLS.md` + `docs/ENGINES.md` there).
Sources for this file: the repo `pyproject.toml` dependency lists, the
offshore catalog pattern, and the 2026-12-04 candidate paste (tier 1 / tier 2
/ skip lists). Nothing here claims a tool runs until its status says so.

## Status vocabulary

Adapted from offshore_simulations (`tested · wired · installed · candidate ·
manual · watch`):

- **wired** = in `pyproject.toml` (core or an extra) and called by repo code.
  Not yet proven on real data — CI green is the only evidence so far.
- **candidate** = fits a planned layer step; not installed. Tier 1 of the
  2026-12-04 paste lands here.
- **watch** = tier 2 of the paste; not on the pre-16-Dec plan.
- **parked** = deliberately deferred until after 16 Dec 2026 (VR/3D, MATSim,
  Blender/Rhino visuals). Parked is a decision, not an oversight.

**runs-on**: `CLI` (nbd) · `MCP` (nbd-mcp, 30 tools) · `Actions` (GitHub
runner, network arm) · `laptop-offline` (venue machine, `NBD_OFFLINE=1`) ·
`VR-3D` (post-event only).
**licence**: `verify` = not confirmed from a source read for this catalog;
read it before copying anything. GPL code runs as a separate process, never
imported (offshore house rule).
**companies**: vegvesen · glitre · fusen · statsbygg · siemens · grieg.

## L0 — Sources (connectors)

Real data enters only through Actions fetch or a laptop prefetch; the venue
machine never calls these live. Full connector detail in §Connectors.

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| requests | HTTP sessions, retries | wired | verify | Actions, laptop-offline | all |
| hvakosterstrommen prices API | hourly spot prices NO1–NO5 | wired | verify | Actions | fusen, glitre |
| PVGIS (EU JRC) | seriescalc, hourly PV | wired | verify | Actions | fusen |
| NVDB API v4 (Vegvesen) | vegobjekter 570/540/60/105/581 | wired | verify | Actions | vegvesen |
| Trafikkdata API (Vegvesen) | GraphQL traffic_points, byHour | wired | verify | Actions | vegvesen |
| Frost API (MET Norway) | observations v0 | wired | verify | Actions | glitre, fusen, statsbygg |
| BarentsWatch AIS | latest positions, OAuth2 | wired | NLOD | Actions | grieg |
| Entur Journey Planner | departures, GTFS | wired | open, credit Entur | Actions | vegvesen |
| Brønnøysund (brreg) | entity lookup, registry enrich | wired | verify | Actions | all |
| ENTSO-E Transparency | entsoe-py client | candidate | verify | Actions | glitre, fusen |
| NORA3 hindcast (MET) | wind/wave OPeNDAP subsets | candidate | CC-BY-4.0 | Actions | grieg |
| Kystverket Historic AIS (HAIS) | GeoParquet orders | watch | open (offshore cat.) | Actions | grieg |

## L1 — Canonical data

One schema per entity type; a changed API must fail loudly here, not
silently downstream.

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| pandas | DataFrame core | wired | verify | CLI, MCP, laptop-offline | all |
| numpy | arrays, BLAS | wired | verify | CLI, MCP, laptop-offline | all |
| pydantic | config/result models | wired | verify | CLI, MCP | all |
| pyyaml | companies.yaml, problems/*.yaml | wired | verify | CLI, MCP | all |
| geopandas | GeoDataFrame, CRS 25832/25833 | wired (extra: ais/geo) | verify | CLI, Actions | vegvesen, grieg |
| osmnx | street graphs, stats | wired (extra: geo) | MIT | Actions, laptop-offline | vegvesen |
| pyosmium | .osm.pbf → OSM elements | wired (extra: pbf) | BSD-2-Clause | Actions, laptop-offline | vegvesen, grieg |
| shapely | buffers, polygon checks | wired | BSD-3-Clause | CLI, Actions | vegvesen |
| Pandera | schema validation per entity | candidate | verify | CLI, Actions (CI) | all |
| DuckDB | SQL over Parquet | candidate | verify | CLI, laptop-offline | all |
| Polars | Rust-core DataFrames | candidate | verify | CLI, laptop-offline | all |
| Parquet (via pandas/pyarrow) | entities/series/runs store | candidate | verify | laptop-offline | all |
| xarray + netCDF4 | OPeNDAP, .sel subsets | candidate | Apache-2.0 / MIT (check) | Actions | grieg |
| H3 | hex indexing | candidate | verify | CLI, Actions | vegvesen, grieg |
| DVC | data versioning | candidate | verify | Actions, laptop-offline | all |

## L2 — Predict

Baseline first, then ML, then intervals. A forecast without a baseline
comparison does not ship.

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| scikit-learn | HistGradientBoosting, IsolationForest | wired | verify | CLI, MCP, laptop-offline | glitre, siemens |
| statsmodels | ETS/ARIMA baselines | wired (extra: ml) | verify | CLI, laptop-offline | glitre, statsbygg |
| lightgbm | GBM alternative | wired (extra: ml) | verify | CLI, laptop-offline | glitre |
| statsforecast | fast statistical forecasts | candidate | verify | CLI, laptop-offline | glitre, statsbygg |
| MAPIE | conformal intervals, crossing P | candidate | verify | CLI, laptop-offline | glitre |
| SHAP | feature attribution | candidate | verify | CLI | glitre, siemens |
| PyOD | outlier detectors | candidate | verify | CLI, laptop-offline | siemens |
| stumpy | matrix profile, discords | candidate | verify | CLI, laptop-offline | siemens |
| tsfresh | time-series features | candidate | verify | CLI | siemens |
| lifelines | survival / time-to-failure | candidate | verify | CLI | siemens |
| PyMC / bambi | empirical-Bayes crash models | watch | verify | CLI | vegvesen |
| bge-m3 / NB-BERT | Norwegian embeddings | watch | verify | laptop-offline | statsbygg |
| Qdrant + Ragas | vector store, RAG eval | watch | verify | laptop-offline | statsbygg, siemens |

## L3 — Simulate

Ensemble with common random numbers is the simulation layer today; rich
simulators are candidates, not claims (see §Simulation).

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| ensemble (ours) | Monte Carlo, CRN, paired CI | wired | ours | CLI, MCP, laptop-offline | all |
| movingpandas | trajectories, stop detection | wired (extra: ais) | BSD-3-Clause | CLI, Actions | grieg, vegvesen |
| pyais | NMEA AIS decode | wired (extra: ais) | MIT | Actions | grieg |
| pvlib | PV performance models | wired (extra: energy) | verify | CLI, laptop-offline | fusen |
| pandapower | feeder load flow | wired (extra: grid) | verify | CLI, laptop-offline | glitre |
| SimPy | discrete-event replay | candidate | MIT | CLI, laptop-offline | vegvesen, grieg |
| OpenCLSim | vessel logistics, weather windows | candidate | MIT | CLI, laptop-offline | grieg |
| PyPSA | energy system optimisation | candidate | verify | CLI | glitre, fusen |
| searoute | sea-route geometry | candidate | Apache-2.0 | CLI, laptop-offline | grieg |
| metocean-api | NORA3 point series | candidate | verify | Actions | grieg |
| WOMBAT (NREL) | offshore-wind O&M DES | watch | Apache-2.0 | CLI | grieg |
| ORBIT (NREL) | offshore-wind installation DES | watch | Apache-2.0 | CLI | grieg |
| SUMO | road traffic microsim | watch | verify | laptop-offline | vegvesen |
| EnergyPlus + eppy | building energy models | watch | verify | laptop-offline | statsbygg |
| OpenDSS | distribution grid sim | watch | verify | CLI | glitre |
| emobpy / SpiceEV | EV charging profiles | watch | verify | CLI | glitre, fusen |
| FlexMeasures / OpenSTEF | flex scheduling, load forecasting | watch | verify | CLI | glitre |
| MATSim | agent transport sim | parked | verify | — | vegvesen |

## L4 — Optimise

See §OR for solver classes and the exact/heuristic split.

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| scipy.optimize | linprog / milp on HiGHS | wired | verify | CLI, MCP, laptop-offline | glitre, fusen, statsbygg |
| ortools | CP-SAT, routing solver | wired (extra: routing) | Apache-2.0 | CLI, laptop-offline | vegvesen, grieg |
| highspy | HiGHS direct API | candidate | verify | CLI, laptop-offline | glitre, fusen |
| PyVRP | HGS CVRP/VRPTW | candidate | MIT | CLI, laptop-offline | vegvesen, grieg |
| Pyomo | algebraic MIP modelling | candidate | verify | CLI | all |
| CVXPY | convex modelling | candidate | verify | CLI | glitre, fusen |
| VROOM | C++ VRP engine, JSON API | watch | BSD-2-Clause | CLI | vegvesen |
| r5py | multimodal travel-time matrices | watch | MIT or GPL-3.0 | Actions | vegvesen |
| OpenTripPlanner | multimodal routing server | watch | verify | laptop-offline | vegvesen |

## L5 — Gates

Gates are the definition of done: no gates, no merge, no table number.

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| report.py (ours) | gates G0–G6, report.json refusal | wired | ours | CLI, Actions (CI) | all |
| verdict.py (ours) | sweep / lookup / assert_straddle | wired | ours | CLI, laptop-offline | glitre, fusen |
| regret.py (ours) | closed-loop ladder, soc_check, conformal | wired | ours | CLI, laptop-offline | glitre, grieg |
| pytest | test suite, latency gate | wired (extra: dev) | verify | Actions (CI), CLI | all |
| ruff | lint/format gate | candidate | verify | Actions (CI) | all |
| MLflow | run tracking, run_id evidence | candidate | verify | CLI, Actions | all |
| Pandera (gate G0) | schema gate in CI | candidate | verify | Actions (CI) | all |

## L6 — Deliver

One-file brief, offline, under 2 s; demos under 60 s on the venue laptop.

| Tool | Subtools | Status | Licence | Runs-on | Companies |
|---|---|---|---|---|---|
| mcp (Python SDK) | nbd-mcp server, 30 tools | wired (extra: mcp) | verify | MCP | all |
| MCP run gateway (ours) | run_workflow, get_run, list_runs, compare_runs, explain_kpi; run_id + provenance; refused runs carry no KPI numbers | wired | ours | MCP | all |
| cli.py (ours) | nbd demo/probe/pull-data/companies | wired | ours | CLI | all |
| decision.py (ours) | Decision Card, ELICIT sheets, 48 h follow-up | wired | ours | CLI, MCP | all |
| marimo | reactive notebooks, live demo | candidate | verify | laptop-offline | all |
| Quarto / Typst | one-pager per company | candidate | verify | laptop-offline | all |
| Plotly | interactive charts | candidate | verify | laptop-offline | all |
| pydeck / kepler.gl | map visualisation | candidate | verify | laptop-offline, VR-3D | vegvesen, grieg |
| Archify | architecture diagrams (this map) | candidate | Apache-2.0 | CLI | all |
| Ollama + Qwen (local) | offline LLM fallback | candidate | verify | laptop-offline | all |
| Docling | PDF parsing for documents | watch | verify | CLI | statsbygg |
| IfcOpenShell | IFC building models | watch | verify | CLI | statsbygg |
| ultralytics / anomalib | bridge-inspection imagery | watch | verify | CLI | vegvesen |

## OR — solvers by class

Exact solvers certify; heuristics scale. A heuristic number without an
exact bound (or a stated gap) is a claim, not a result.

| Class | Tool | Status | Exact? | Notes |
|---|---|---|---|---|
| LP | scipy linprog (HiGHS) | wired | exact | Battery/flex dispatch, sizing sweeps |
| MILP | scipy milp (HiGHS) | wired | exact (bound) | Portfolio selection, retrofit order |
| MILP (direct) | highspy | candidate | exact (bound) | Faster model build than scipy wrapper |
| MIP modelling | Pyomo + HiGHS | candidate | exact (bound) | Offshore pattern: Pyomo twin certifies heuristics |
| Convex | CVXPY | candidate | exact | Dispatch with convex costs |
| CVRP / VRPTW | OR-Tools routing | wired (extra) | heuristic | Winter routes, rotations |
| CVRP / VRPTW / PDP | PyVRP (HGS) | candidate | heuristic | Offshore-tested; wrapper owed |
| Scheduling / sync | OR-Tools CP-SAT | wired (extra) | exact (bound) | Shift and synchronisation constraints |
| Stochastic / robust | ensemble (ours) + regret ladder | wired | scenario-based | CRN paired CI; split-half select_and_confirm owed |
| Break-even surfaces | verdict.sweep/lookup (ours) | wired | precomputed | Solved at home, looked up at table (G6 straddle) |
| Rich VRP (fast) | VROOM | watch | heuristic | Big instances, quick baselines |

## Simulation — engines by question

| Question | Engine | Status | Weather | Notes |
|---|---|---|---|---|
| Does the plan survive time? | ensemble replay (ours) | wired | scenario draws | Current L3; paired seeds across options |
| Vessel ops under weather windows | OpenCLSim | candidate | native windows | Offshore-tested adapter pattern exists |
| Queues, berths, shift logic | SimPy | candidate | via series | DES core; replay cross-check owed |
| Feeder behaviour | pandapower | wired (extra) | load series | Load flow, overload hours |
| PV yield | pvlib + PVGIS | wired (extra) | irradiance series | Sizing curve input |
| Energy-system scale | PyPSA | candidate | time series | Beyond single-feeder scope |
| Offshore-wind O&M / install | WOMBAT / ORBIT | watch | hourly Hs/wind | Wrong domain for Grieg PSV work; reference only |
| Road traffic flow | SUMO | watch | — | Only if a Vegvesen problem needs microsim |
| Buildings | EnergyPlus/eppy | watch | degree-days | Only with a real building model |
| Grid + EV | OpenDSS, emobpy/SpiceEV | watch | load series | Post-event depth |
| City-scale agents | MATSim | parked | — | Skip before 16 Dec (paste ruling) |

## Connectors — keyless vs secret

Secrets live only in GitHub Actions secrets / Secure Vault, never in chat,
files, or commits. Secret names are exact and must not be renamed.

| Connector | Auth | Status | Runs-on | Companies |
|---|---|---|---|---|
| hvakosterstrommen prices | keyless | wired | Actions | fusen, glitre |
| PVGIS seriescalc | keyless | wired | Actions | fusen |
| NVDB v4 | keyless + `X-Client` header | wired | Actions | vegvesen |
| Trafikkdata GraphQL | keyless | wired | Actions | vegvesen |
| Brønnøysund brreg | keyless | wired | Actions | all |
| Entur | client name (defaults `astheno-nbd`) | wired | Actions | vegvesen |
| Frost (MET) | secret `FROST_CLIENT_ID` | wired, secret not set | Actions | glitre, fusen, statsbygg |
| BarentsWatch AIS | secrets `BARENTSWATCH_AIS_CLIENT_ID/_SECRET` | wired, secrets not set | Actions | grieg |
| ENTSO-E | token (candidate client entsoe-py) | candidate | Actions | glitre, fusen |
| NORA3 (MET THREDDS) | keyless OPeNDAP | candidate | Actions | grieg |

## Rust accelerator slots

Python stays the research/connectors/MCP layer; Rust accelerates proven
hot loops behind unchanged contracts (`report.json`, same Python API).
Sequence: profile first, then kernel — never a rewrite on enthusiasm.

| Slot | Mechanism | Status | Target |
|---|---|---|---|
| DataFrames | Polars (Rust core) | candidate | Hot pandas paths in L1/L2 |
| Monte Carlo replay | PyO3/maturin kernel | candidate | Ensemble at 10k scenarios (L3) |
| AIS decode | PyO3 kernel | candidate | pyais replacement if profiling demands |
| Graph processing | PyO3 kernel | candidate | NVDB/OSM joins (L1) |
| Venue binary | Rust sidecar, static | candidate | Offline <2 s brief path (L6) |

## VR / 3D — parked (post-event only)

| Tool | Status | Licence | Notes |
|---|---|---|---|
| kepler.gl / pydeck | candidate (2D maps now) | verify | VR-3D use parked; flat maps allowed pre-event |
| Blender (+ BlenderMCP) | parked | MIT (BlenderMCP) | Skip before 16 Dec (paste ruling) |
| Rhino MCP | parked | verify | Existing setup; visuals post-event |
| deck.gl 2.5D (offshore) | parked | verify | Offshore render stack; separate product |

## Build tooling

| Tool | Status | Licence | Runs-on | Role |
|---|---|---|---|---|
| uv | candidate | verify | laptop-offline, Actions | venv + installs (paste bootstrap) |
| git + gh CLI | candidate | verify | laptop-offline | Repo, PRs, workflow dispatch by hand |
| pytest | wired (extra: dev) | verify | Actions (CI) | Gates as tests |
| ruff | candidate | verify | Actions (CI) | Lint gate |
| MLflow | candidate | verify | CLI | Run evidence |
| DVC | candidate | verify | Actions | Data versions |
| Archify | candidate | Apache-2.0 | CLI | Diagrams-as-code (candidate.json → offline HTML) |
