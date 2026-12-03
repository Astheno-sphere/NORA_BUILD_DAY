# Architecture

One idea runs through every module: **baseline, then ML, then optimise**. Companies
already have the baseline. ML predicts. Optimisation turns the prediction into a decision
under their real constraints (budget, schedule, feeder limit). Most AI pitches stop at
layer two; this repo is built to land layer three.

```
            +-------------------------------------------------------------+
  Claude    |  mcp_server.py   15 tools: get_*, optimise_*, solve_<company>|
  Desktop / +-------------------------------------------------------------+
  Code      |  cli.py          nbd demo | prefetch | sources              |
            +-------------------------------------------------------------+
            |  solutions/      fusen  glitre  vegvesen  statsbygg          |
            |                  siemens  grieg     -> Result (one shape)    |
            +-------------------------------------------------------------+
            |  engines/        forecast.py  (seasonal naive, GBM)          |
            |                  optimise.py  (LP/MILP on scipy HiGHS)       |
            |                  anomaly.py   (rolling z, IsolationForest)   |
            +-------------------------------------------------------------+
            |  connectors/     live.py      prices, Frost, PVGIS,          |
            |                               NVDB, Trafikkdata              |
            |                  synthetic.py seeded, same column shapes     |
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

## Adding a company or a new problem on the day

1. Copy any `solutions/*.py`, keep the `run(**params) -> Result` signature.
2. Register it in `solutions/__init__.py`. CLI and MCP pick it up automatically.
3. Reuse an engine; only write a new one if the decision type is new.

## Design choices

- **scipy HiGHS** instead of PuLP / Gurobi: no licence, no extra binary, same solver
  quality for these sizes. PuLP 4 also changed its API; scipy has not.
- **MCP SDK 1.x and 2.x** both supported (`FastMCP` was renamed `MCPServer` in 2.x).
- **Seeded synthetic data** so numbers are reproducible in front of a company.
