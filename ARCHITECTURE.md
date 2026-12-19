# Architecture

One idea runs through every module: **baseline, then ML, then optimise**. Companies
already have the baseline. ML predicts. Optimisation turns the prediction into a decision
under their real constraints (budget, schedule, feeder limit). Most AI pitches stop at
layer two; this repo is built to land layer three.

```
            +-------------------------------------------------------------+
  Claude    |  mcp_server.py   37 tools: get_*, company_*, optimise_*,     |
            |                  plan_routes, weather_windows, run_workflow,|
            |                  get_run, list_runs, compare_runs,            |
            |                  explain_kpi, solve_<name>                    |
  Desktop / +-------------------------------------------------------------+
  Code      |  cli.py          nbd demo | prefetch | sources              |
            +-------------------------------------------------------------+
            |  companies.py    data/companies.yaml + Bronnoysund registry  |
            +-------------------------------------------------------------+
            |  solutions/      fusen  glitre  glitre_choices  vegvesen     |
            |                  vegvesen_winter  statsbygg  siemens  grieg  |
            |                  grieg_offshore      -> Result (one shape)   |
            +-------------------------------------------------------------+
            |  engines/        forecast.py  (seasonal naive, GBM)          |
            |                  optimise.py  (LP/MILP on scipy HiGHS)       |
            |                  anomaly.py   (rolling z, IsolationForest)   |
            |                  ensemble.py  (Monte Carlo, common random #) |
            |                  routing.py   (CVRP: OR-Tools, NN+2opt)      |
            |                  weather.py   (Hs series, weather windows)   |
            +-------------------------------------------------------------+
            |  connectors/     live.py      prices, Frost, PVGIS,          |
            |                               NVDB, Trafikkdata, Bronnoysund,|
            |                               BarentsWatch AIS, Entur        |
            |                  probes.py    weekly health check            |
            |                  synthetic.py seeded, same column shapes     |
            +-------------------------------------------------------------+
            |  vendor/offsim/  borrowed from offshore_simulations (pinned)  |
            +-------------------------------------------------------------+
            |  core/           http.py  live -> .cache -> synthetic        |
            |                  result.py  KPIs, approach, pilot, CSV       |
            +-------------------------------------------------------------+
```

## Fallback chain (why the demo cannot die on venue Wi-Fi)

`live API` -> `.cache/` (filled by `nbd prefetch` at home) -> `synthetic.py` (same columns).
Every result reports `data_source` so you never present synthetic numbers as real.

## Company map

| Company | Problem hypothesis | Baseline | ML | Optimise | Data hook |
|---|---|---|---|---|---|
| FUSen | Battery next to rooftop PV: does it pay? | PV only | PV / load forecast | LP dispatch: arbitrage + peak tariff | PVGIS, spot prices |
| Glitre Nett | Connect queued customers before reinforcement | Same hour last week | GBM + temperature | Flex dispatch LP with overload penalty | Frost, AMS (theirs) |
| Statens vegvesen | Risk map to funded measures | Black-spot list | Poisson GLM + empirical Bayes | 0/1 knapsack MILP | NVDB 570, 540 |
| Statsbygg | Retrofit priority under budget | Worst kWh/m2 first | Savings model (next) | 0/1 knapsack MILP | Energimerke, metering |
| Siemens | Predictive maintenance lead time | Fixed vibration limit | z-score + IsolationForest | Alarm persistence / trade-off | Historian export |
| Grieg | Fuel and CO2 per voyage | Leg-by-leg schedule | Fuel curve from noon reports (next) | Convex speed LP | Kystverket AIS |
| Glitre Nett (choices) | Reinforce vs battery vs flex vs wait | Do nothing / deterministic rule | Monte Carlo over winters, growth, connections | Battery LP inside each run, paired CI | Frost, AMS |
| Statens vegvesen (winter) | Plough and salting routes | Fixed compass districts | Snow / road temp forecast (next) | CVRP, priority-first variant | NVDB, OSM roads |
| Grieg (offshore) | PSV fuel under North Sea weather | Full speed, wait on DP | 80 synthetic winters, sourced PSV bands | Rollout speed choice under deadline | NORA3, BarentsWatch AIS |

## Data path for live numbers

```
GitHub Actions (fetch-data, daily) --reaches APIs--> .cache + registry --> release data-latest
laptop / Claude workspace / venue:  nbd pull-data  --> .cache  --> every connector reads it as "cache"
```

## Adding a company or a new problem on the day

1. Copy any `solutions/*.py`, keep the `run(**params) -> Result` signature.
2. Register it in `solutions/__init__.py`. CLI and MCP pick it up automatically.
3. Reuse an engine; only write a new one if the decision type is new.

## Design choices

- **scipy HiGHS** instead of PuLP / Gurobi: no licence, no extra binary, same solver
  quality for these sizes. PuLP 4 also changed its API; scipy has not.
- **MCP SDK 1.x and 2.x** both supported (`FastMCP` was renamed `MCPServer` in 2.x).
- **Seeded synthetic data** so numbers are reproducible in front of a company.

## MapPackage and Rayon site context

Rayon Maps is integrated as a precomputed L0 `site_context` layer in the
shared MapPackage contract ([docs/MAP_PACKAGE.md](docs/MAP_PACKAGE.md)). It
supplies layered CAD figure-ground for company/site staging, exploded views
and path visualisation, cached before the event so table demos remain offline.

It does not replace NVDB/OSM graph data, Entur schedules, Kartverket
DTM/addresses/place names, or observed operational data. L4 provenance gates
record source, licence, CRS, bbox and authority for every layer; L5 numbers
still come only from `report.json`. When Kartverket hosts are blocked,
fetch/cache through Actions or a laptop, or use a labelled DEM fallback.

## Scientific evidence and interactive control plane

```mermaid
flowchart TD
    A["CLI · MCP · browser"] --> B["system.run_workflow"]
    B --> C["Connectors · engines · solutions"]
    C --> D["G0–G6 method gates"]
    D -->|refuse| E["workflow record · diagnostics only"]
    D -->|pass| F["Method artifacts · sensitivity sweep"]
    F --> G["science packet · provenance metadata"]
    G --> H["load_run · hash recheck"]
    H -->|mismatch| E
    H -->|integrity passes| I["Run inspector · scenario comparison"]
    I --> J["Independent scientific review blocked"]
    K["Curated capability registry"] --> A
    K --> L["Implemented connector definitions"]
    K --> M["Candidates · documentation · access constraints"]
```

The control plane consumes the same stored run data as CLI/MCP. Its capability
catalogue distinguishes implemented connector definitions from research candidates
and records access, licence, documentation and verification status. Its sensitivity
view compares evaluated scenarios only, with no interpolation or invented results.
Its scientific status panel rechecks stored packet integrity and exposes missing
review requirements, not a grant of operational approval.

Packet consistency checks bind available code, outputs and provenance metadata.
Raw input replay is not available for legacy method demos; independent domain
validation and metric-unit review remain required. A successful hash check is
not a proof of scientific validity, a signature or a security sandbox.
