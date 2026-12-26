<p align="center"><img src="assets/logo.png" alt="NORA Build Day" width="560"></p>

# NORA Build Day

**Industrial simulation and decision research · Phase 1 / untested**

[Programme and claim ledger](docs/PROGRAMME.md) · [Manual Intervention Register](docs/MANUAL.md) · [Optional adapters](docs/OPTIONAL.md) · [Verification runbook](docs/RUNBOOK.md)

Run `NBD_OFFLINE=1 nbd serve` in an installed checkout, then open [Industrial workspaces](http://127.0.0.1:3000/workspaces).

|Study|Question|Model notes|
|---|---|---|
|[Statens vegvesen · Winter](http://127.0.0.1:3000/workspaces#winter)|How does losing a truck change legal service, material use and missed trips under matched weather?|[Directed routing and salt balance](docs/WINTER-LAB.md)|
|[Statens vegvesen · Safety](http://127.0.0.1:3000/workspaces#safety)|Which treatments enter a constrained portfolio as budget or downside weight changes?|[Risk and uncertainty](docs/SAFETY-INSTALL.md)|
|[FUSen · Solar](http://127.0.0.1:3000/workspaces#solar)|How do annual hourly energy flows, wear and replacement costs affect sampled designs?|[Customer CSV and assumptions](docs/SOLAR-LAB.md)|
|[FUSen · Installation](http://127.0.0.1:3000/workspaces#install)|How do staging and sequencing affect team movement, crane queues and rework?|[Team simulation](docs/SAFETY-INSTALL.md)|

The studies share private experiment exports, input snapshots, declared assumptions and independent arithmetic screens. Research results cannot authorise dispatch, investment or payroll. Save the original JSON privately for replay.

**Engineering labs · unverified draft**  
Explore winter treatment, road safety investment, solar storage and installation productivity. [Experiment guide, baseline scores and roadmap](docs/ENGINEERING-LABS.md) · [Open the labs after starting the local server](http://127.0.0.1:3000/labs)

The four workflow views share evidence gates. Storm, crew replay and finance are separate experiments. The battery surface now reports savings after wear for the modelled window. Retire downstream references to `saving_nok_per_year_est` and use `net_saving_nok_window` with explicit dates.

<picture><source media="(prefers-color-scheme: dark)" srcset="assets/arch-dark.svg"><img alt="Decision engine architecture" src="assets/arch-light.svg"></picture>

*Interactive version: [docs/architecture.html](docs/architecture.html) · System map: [docs/SYSTEM.md](docs/SYSTEM.md) · How it works: [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) · Reality ledger: [docs/LEDGER.md](docs/LEDGER.md) · Tool map: [docs/TOOLS.md](docs/TOOLS.md) · Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md) · Backtests: [docs/BACKTEST.md](docs/BACKTEST.md) · BarentsWatch AIS: [docs/BARENTSWATCH-AIS.md](docs/BARENTSWATCH-AIS.md) · OSM twin: [docs/OSM-TWIN.md](docs/OSM-TWIN.md)*


[![ci](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/workflows/ci.yml/badge.svg)](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/workflows/ci.yml)

A **decision compiler** for Norwegian operations: problem statement in, defended
decision out. Built for **Problem-Solving Day: AI Students Meet Companies** (NORA +
Digital Norway, 16 Dec 2026, Domus Bibliotheca, Oslo) with Grieg, Siemens, Solenergi
FUSen, Statsbygg, Glitre Nett and Statens vegvesen — and built to outlive the day.

Ten gated decision workflows, each in three layers: **baseline, then ML, then
optimisation**. Live Norwegian data (NVDB, Frost, PVGIS, spot prices, BarentsWatch AIS,
Entur, SSB, Kartverket, MET), per-input provenance labels (`live` / `cache` /
`synthetic` / `mixed`), gates G0–G6 that refuse uncited numbers, backtests with measured
regret, a decision ledger, an OSM digital-twin slice, a FUSen installation waste and
motion workflow, and one MCP gateway (37 tools). Gated workflow results cite their `run_id`; discovery and connector responses expose their own scope and provenance. Runs offline at the table.

**Historical verification, 15 Dec 2026 (prior to the current upgrade):** 11/11 live probes ok, fetch-data all datasets live with zero
synthetic fallbacks, CI green on Python 3.11–3.13, macOS and Windows. Honest limits stay
labelled: company-internal data (meter, AMS/SCADA, historian) is synthetic until a pilot
connects it, and backtests are seeded-synthetic method checks — see
[docs/LEDGER.md](docs/LEDGER.md) and [docs/BACKTEST.md](docs/BACKTEST.md).

## Quick start

```bash
git clone https://github.com/Astheno-sphere/NORA_BUILD_DAY && cd NORA_BUILD_DAY
make setup && source .venv/bin/activate
cp .env.example .env        # optional: add FROST_CLIENT_ID
nbd pull-data               # live data cache built by GitHub Actions (fetch-data workflow)
nbd prefetch                # fetch at home on good Wi-Fi; warms the exact workflow data windows
nbd companies               # the six companies, sorted, with their demos
nbd probe                   # which external sources answer right now
nbd demo all                # nine method demos -> out/*.json + out/*.csv
NBD_OFFLINE=1 nbd demo all  # what you run at the venue if Wi-Fi fails
nbd contracts               # data contracts, timestamped Parquet snapshots, drift alerts
nbd backtest                # last-winter regret and calibration evals (CI gate)
nbd decision list           # stored decisions, review dates and measured regret
pytest
```

## Run the control plane (web)

```bash
nbd serve                              # console on http://127.0.0.1:3000
nbd serve --host 0.0.0.0 --port 3000   # preview from a VM or another machine
```

The console shows the seven architecture layers, the current tool catalog, nine data sources
and ten decision workflows. Run one workflow or all ten in sequence. Each run compiles
a Decision Card, checks gates G0-G6, builds a real sensitivity surface and writes a
gated folder:

```text
out/system/<run_id>/  card.json  report.json  brief.html  result.json  result.csv  workflow.json
                     science.json  provenance.json
```

The same runner from the terminal:

```bash
nbd system                 # layers, ready counts, sources, workflows
nbd workflow glitre        # one gated run -> out/system/<run_id>/
nbd workflow all           # all ten; exit 1 if any gate refuses
nbd capabilities            # curated scientific resources, licences and limitations
nbd capabilities weather --executable  # implemented connector definitions only
nbd verify-run <run_id>      # recheck the stored scientific packet and output hashes
```

Every run records where each input came from: `live`, `cache` or `synthetic`. Mixed runs
are labelled `mixed`. The inspector, `report.json`, `brief.html` and the console show
the label for each input, while `nbd prefetch` warms the exact connector windows the
workflows use so an offline run can read cached data instead of falling back.

Every connector output also passes a Pandera contract and lands in a timestamped Parquet
snapshot. A changed schema records a drift alert (`nbd contracts`). Last-winter
backtests publish regret and calibration next to the demo (`nbd backtest`,
[docs/BACKTEST.md](docs/BACKTEST.md)), and the decision ledger stores a gated choice,
owner, review date and measured outcome (`nbd decision list|record|outcome`).

FUSen description page, metadata, capabilities and research pack:
[docs/FUSEN-INSTALL.md](docs/FUSEN-INSTALL.md). FUSen has two workflows:
`nbd workflow fusen` for battery size and dispatch next to PV, and
`nbd workflow fusen_install` for installation waste, an 11-code movement taxonomy,
rater reliability, a sensor check and a team gain-share rule with a quality guardrail.

### Interactive evidence workbench

- **Capabilities**: search names, domains, descriptions and limitations; filter by domain, access type and integration status. The separate registry contains implemented connector definitions and research candidates, including licensed and restricted tools. Candidate entries are not executable adapters. Documentation-reviewed does not mean independently validated or currently reachable.
- **Method evidence**: the run inspector displays the method-only scope, blocked review checks, packet and manifest hashes, per-input provenance, and a recheck button that requests the stored run from the engine. A failed integrity check withholds decision numbers and artifacts from the console. Output and metadata hashes are tamper-evident consistency checks, not signatures or independent scientific validation.
- **Sensitivity comparison**: numeric sweeps display only computed points on data-scaled axes (no interpolation); categorical sweeps display evaluated winners. Select an evaluated scenario and a reference to compare their recorded outputs. This is not a new optimization run or a recommendation for field use. The winter workflow additionally offers three pre-set experimental shift budgets (260, 340 and 400 km) for the next individual run. The default may refuse when coverage or shift constraints fail; run-all retains default parameters. These hypothetical shift budgets are not recommended schedules.

The new scientific packets use the available input metadata, not archived original input bytes. Raw input replay, independent domain validation and metric-unit review remain blocked; no legacy method demo has operational approval. Verify or recheck a packet before reusing numerical results.

Full wiring map, gate definitions and HTTP API: [docs/SYSTEM.md](docs/SYSTEM.md).

## OSM digital twin slice

A real OpenStreetMap slice for Molde and Furneset sits beside the gated workflows:

```bash
nbd osm fetch              # cache the dated Overpass extract and metadata
nbd osm pbf --pbf FILE     # ingest a Geofabrik PBF into the same cache
nbd osm slice              # graph, A* route, transient state, SVG plates -> out/osm/molde/
nbd workflow vegvesen_winter --osm   # trial workflow on the OSM graph
```

It builds a 7,530-edge graph, routes Molde centre to the Furneset ferry terminal over
road edges and the OSM ferry way, joins the next Entur departure after quay arrival,
adds a buffered OSM bay mask, writes 30 s state rows and renders two deterministic
plates with ODbL attribution. The `--osm` workflow flag is off by default. It is a
scenario estimate on real OSM geometry, not company evidence. Plan, provenance and
open gaps: [docs/OSM-TWIN.md](docs/OSM-TWIN.md).

## Use it from Claude (MCP)

Claude Desktop `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "nora-build-day": {
      "command": "/ABSOLUTE/PATH/NORA_BUILD_DAY/.venv/bin/nbd-mcp",
      "env": { "NBD_OFFLINE": "0", "NBD_CACHE_DIR": "/ABSOLUTE/PATH/NORA_BUILD_DAY/.cache" }
    }
  }
}
```

Claude Code: `claude mcp add nora-build-day -- /ABSOLUTE/PATH/NORA_BUILD_DAY/.venv/bin/nbd-mcp`

37 tools: data (`get_spot_prices`, `get_temperature`, `get_pv_production`, `get_road_objects`,
`get_traffic_points`, `get_company_registry`, `get_ais_positions`, `get_departures`), company database
(`list_companies`, `company_profile`), solvers (`optimise_battery`, `optimise_portfolio`, `optimise_speeds`,
`plan_routes`, `weather_windows`), gated run tools (`run_workflow`, `get_run`, `list_runs`, `compare_runs`,
`explain_kpi`, `verify_scientific_run`), five capability discovery/source tools
(`discover_capabilities`, `capability_health`, `fetch_met_forecast`, `fetch_nvdb_road_objects`,
`search_crossref_publications`), and one `solve_<name>` per demo. The `solve_<name>` tools and `run_workflow` use the same
gated runner. Every run number carries `run_id` and provenance. A refused run returns no KPI numbers.

There is one MCP gateway, not many servers. Cite gated decision outputs by run:
`explain_kpi(run_id, kpi)` returns the value, unit, source, gates and input labels for one number.

## What data each workflow uses

Live or cached connector data enters where a matching source exists; every other input
stays a labelled synthetic fallback. A run's headline numbers change with its inputs,
so read the labels in `workflow.json`, `report.json`, `brief.html` or the console.

| Workflow | Live or cached inputs when available | Synthetic fallback inputs |
|---|---|---|
| FUSen | PVGIS hourly PV output; day-ahead spot prices | Building load (meter data not connected) |
| FUSen (installation) | None: no site export or video source | Sites, waste streams, coded movement, sensor check and costs |
| Glitre Nett | Frost hourly temperature (with key or cache); day-ahead prices | Feeder load (AMS/SCADA not connected) |
| Glitre Nett (choices) | Frost temperature (Drammen, week 2026-01-12) when available; day-ahead prices for the reference winter week | Load and cost assumptions |
| Statens vegvesen | NVDB 570 accidents and speed limits; NVDB 540 traffic volumes (AADT) joined per road and stretch (capped Molde extract) | Stretch length, curvature, tunnel, ice days and measure costs |
| Statens vegvesen (winter) | Trafikkdata traffic point locations near Molde | Segment lengths and road priority |
| Statsbygg | Mean day-ahead price over 14 days | Building portfolio and retrofit data |
| Siemens | None: no open historian connector | Machine sensor history |
| Grieg | AIS median speed (with keys or cached AIS) | Voyage legs and fuel curve |
| Grieg (offshore) | AIS median speed (with keys or cached AIS) | Wave scenarios and voyage model |

These are method demos, not company results. Never present a synthetic or mixed run as a
company result; every output carries per-input labels and `data_source`.

## Borrowed from offshore_simulations

`src/nbd/vendor/offsim/`: PSV wave-height bands (Gribkovskaia 2022), BarentsWatch AIS client, Entur client,
AIS processing. Plus the patterns: Monte Carlo with common random numbers, OR-Tools routing, live probes,
and GitHub Actions as the network arm. Re-sync with `tools/sync_offsim.sh`.

## GitHub layer

| Workflow | When | Does |
|---|---|---|
| `ci` | every push / PR | tests on Python 3.11 to 3.13, offline demos, eval gate, MCP smoke test |
| `fetch-data` | daily + manual | live API pulls + Brønnøysund enrich, published as release `data-latest` |
| `live-check` | weekly + manual | probes every source, opens an issue when one breaks |

Secrets to add (Settings, Secrets and variables, Actions): `FROST_CLIENT_ID`, `FROST_CLIENT_SECRET`,
`BARENTSWATCH_AIS_CLIENT_ID`, `BARENTSWATCH_AIS_CLIENT_SECRET`; variable `ENTUR_CLIENT_NAME`.

## Layout

See [ARCHITECTURE.md](ARCHITECTURE.md). Resume state for multi-session work:
[STATE.md](STATE.md). Table playbook: [docs/PLAYBOOK.md](docs/PLAYBOOK.md).

## Tools — build the engine with these

The flow, layer by layer. Every tool below is in the full catalog with
subtools, licences and where it runs: [docs/TOOLS.md](docs/TOOLS.md).

**L0 Sources (live Norwegian data)** →
![NVDB](https://img.shields.io/badge/NVDB-Statens_vegvesen-FF6B00?style=flat)
![Frost](https://img.shields.io/badge/Frost-MET_Norway-005EB8?style=flat)
![PVGIS](https://img.shields.io/badge/PVGIS-EU_JRC-003399?style=flat)
![Spot prices](https://img.shields.io/badge/Spot_prices-hvakosterstrommen-FFB800?style=flat)
![AIS](https://img.shields.io/badge/AIS-BarentsWatch-0077B6?style=flat)
![Entur](https://img.shields.io/badge/Entur-transit-EC700C?style=flat)
![Brønnøysund](https://img.shields.io/badge/Br%C3%B8nn%C3%B8ysund-registry-333333?style=flat)

**L1 Canonical (schemas or it fails loudly)** →
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-data-150458?logo=pandas&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-arrays-013243?logo=numpy&logoColor=white)
![Pandera](https://img.shields.io/badge/Pandera-schemas-6B1E2E?style=flat)
![Polars](https://img.shields.io/badge/Polars-fast_frames-CD792C?style=flat)
![DuckDB](https://img.shields.io/badge/DuckDB-query-FFF000?style=flat)

**L2 Predict (baseline first, then ML, honest intervals)** →
![scikit-learn](https://img.shields.io/badge/scikit--learn-GBM-F7931E?logo=scikitlearn&logoColor=white)
![LightGBM](https://img.shields.io/badge/LightGBM-boosting-02569B?style=flat)
![statsforecast](https://img.shields.io/badge/statsforecast-baselines-00B4AB?style=flat)
![MAPIE](https://img.shields.io/badge/MAPIE-conformal-7B2CBF?style=flat)

**L3 Simulate (many futures, same seeds)** →
![SimPy](https://img.shields.io/badge/SimPy-discrete_event-2E7D32?style=flat)
![OpenCLSim](https://img.shields.io/badge/OpenCLSim-logistics-00838F?style=flat)
![pandapower](https://img.shields.io/badge/pandapower-grid-C2185B?style=flat)
![pvlib](https://img.shields.io/badge/pvlib-solar-F9A825?style=flat)
![GeoPandas](https://img.shields.io/badge/GeoPandas-geo-139C5A?style=flat)
![OSMnx](https://img.shields.io/badge/OSMnx-roads-7EBC6F?style=flat)

**L4 Optimise (plan on forecast, pay on truth)** →
![HiGHS](https://img.shields.io/badge/HiGHS-LP%2FMILP-1565C0?style=flat)
![OR-Tools](https://img.shields.io/badge/OR--Tools-CVRP-4285F4?logo=google&logoColor=white)
![PyVRP](https://img.shields.io/badge/PyVRP-routing-E65100?style=flat)
![SciPy](https://img.shields.io/badge/SciPy-optimise-8CAAE6?logo=scipy&logoColor=white)

**L5 Gates (no gate, no number)** → G0 schema · G1 baseline · G2 feasibility ·
G3 closed-loop · G4 provenance · G5 offline · G6 straddle

**L6 Deliver (offline at the table)** →
![MCP](https://img.shields.io/badge/MCP-37_tools-000000?style=flat)
![CLI](https://img.shields.io/badge/CLI-nbd-24242A?style=flat)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-fetch%2FCI-2088FF?logo=githubactions&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-gates-0A9EDC?logo=pytest&logoColor=white)
![Archify](https://img.shields.io/badge/Archify-diagrams-C9A227?style=flat)

**Planned accelerators** → Rust kernels via PyO3 (profile first, contracts unchanged)

## Event

Built for **Problem-Solving Day: AI Students Meet Companies**, organised by
[NORA](https://www.nora.ai/) and Digital Norway, 16 Dec 2026, Domus
Bibliotheca, Oslo.

<p align="center"><img src="assets/nora-ai-logo.png" alt="NORA.ai" width="220"></p>

*NORA.ai logo © NORA (Norwegian Artificial Intelligence Research Consortium),
used here solely to identify the event this project was built for. This is an
independent student project, not an official NORA publication.*

## Architecture (v2, 2026-12-04)

Interactive diagram (Archify, offline HTML): `docs/architecture.html`
(source: `docs/architecture-candidate.json`, regenerate with
`node bin/archify.mjs finalize architecture docs/architecture-candidate.json docs/architecture.html`).

Layers, each importing only below it: **L0 sources** (NVDB, Trafikkdata,
Frost, PVGIS, prices, AIS, Entur, brreg) → **L1 canonical** (Parquet +
Pandera schemas, DuckDB) → **L2 predict** (baseline → GBM → conformal) →
**L3 simulate** (ensemble with common random numbers, replay) →
**L4 optimise** (HiGHS LP/MILP, OR-Tools CVRP, closed-loop regret ladder) →
**L5 gates** (G0–G6, `report.json` or refuse) → **L6 deliver** (Decision
Card, one-file brief <2 s, 48 h follow-up). Three machines: GitHub Actions
is the network arm (fetch-data, live-check, CI), the laptop is the offline
venue machine (`NBD_OFFLINE=1`, precomputed break-even surfaces, <60 s per
demo), the VM builds and verifies (CI is the executor). MCP (`nbd-mcp`,
37 tools) and CLI (`nbd`) drive the same engine. A control plane (`system.py`,
`web.py`, `nbd serve`) sits above L6 and exposes the same engine in a browser;
it adds no solver or data source. Rust kernels (PyO3) are planned accelerators
behind the same contracts, after profiling.

Reality tags per module: `docs/LEDGER.md`. Problem contracts:
`problems/*.yaml` (one per demo; the spec every agent reads).

## How it works / how to use it

Full explanation, step by step: [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md).
Short version: a problem in plain words becomes a Decision Card; Actions
fetches Norwegian data at home (live → cache → synthetic, always labelled);
baseline → ML → conformal prediction; ensemble simulation on shared futures;
HiGHS/OR-Tools optimisation planned on the forecast and paid on the truth
(closed-loop regret ladder); gates G0–G6 refuse any number that has not
earned it; a one-file brief renders offline in under 2 seconds, and the
company gets a 48-hour follow-up recomputed from their own numbers.

Discoverability keywords: decision engine, operations research, robust
optimisation, closed-loop evaluation, regret, break-even analysis,
Norwegian open data, NVDB, Frost, AIS, MCP, offline-first, reproducible
simulation, Problem-Solving Day, NORA, Digital Norway.

Reality check: [docs/LEDGER.md](docs/LEDGER.md) · Tool map:
[docs/TOOLS.md](docs/TOOLS.md) · Problem contracts: `problems/*.yaml` ·
Diagram: `docs/architecture.html`.

### Scientific execution and review limits

See [Scientific execution](docs/SCIENCE-UPGRADE.md), [benchmark design](docs/SCIENCE-BENCHMARKS.md), and [repository metadata proposal](docs/GITHUB-METADATA.md). The current Mermaid architecture in [ARCHITECTURE.md](ARCHITECTURE.md) covers the review-branch science and visual layers; older generated Archify plates are historical.
