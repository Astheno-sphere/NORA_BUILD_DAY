<p align="center"><img src="assets/logo.png" alt="NORA Build Day" width="560"></p>

# NORA Build Day

<picture><source media="(prefers-color-scheme: dark)" srcset="assets/arch-dark.svg"><img alt="Decision engine architecture" src="assets/arch-light.svg"></picture>

*Interactive version: [docs/architecture.html](docs/architecture.html) · How it works: [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) · Reality ledger: [docs/LEDGER.md](docs/LEDGER.md) · Tool map: [docs/TOOLS.md](docs/TOOLS.md)*


[![ci](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/workflows/ci.yml/badge.svg)](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/workflows/ci.yml)

Toolkit for **Problem-Solving Day: AI Students Meet Companies** (NORA + Digital Norway,
16 Dec 2026, Domus Bibliotheca, Oslo). Companies: Grieg, Siemens, FUSen, Statsbygg,
Glitre Nett, Statens vegvesen.

One working demo per company, each built in three layers: **baseline, then ML, then
optimisation**. Real Norwegian data sources are wired in, an MCP server lets Claude drive
everything, and the whole thing runs offline.

## Quick start

```bash
git clone https://github.com/Astheno-sphere/NORA_BUILD_DAY && cd NORA_BUILD_DAY
make setup && source .venv/bin/activate
cp .env.example .env        # optional: add FROST_CLIENT_ID
nbd pull-data               # live data cache built by GitHub Actions (fetch-data workflow)
nbd prefetch                # or fetch yourself at home, on good Wi-Fi
nbd companies               # the six companies, sorted, with their demos
nbd probe                   # which external sources answer right now
nbd demo all                # six demos -> out/*.json + out/*.csv
NBD_OFFLINE=1 nbd demo all  # what you run at the venue if Wi-Fi fails
pytest
```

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

25 tools: data (`get_spot_prices`, `get_temperature`, `get_pv_production`, `get_road_objects`,
`get_traffic_points`, `get_company_registry`, `get_ais_positions`, `get_departures`), company database
(`list_companies`, `company_profile`), solvers (`optimise_battery`, `optimise_portfolio`, `optimise_speeds`,
`plan_routes`, `weather_windows`) and one `solve_<name>` per demo.

## Demo results (offline, synthetic data, seeded)

| Company | Headline |
|---|---|
| FUSen | 400 kWh battery: peak 197 -> 115 kW, about 121k NOK/yr est. |
| Glitre Nett | Forecast MAPE 10.8 % -> 7.7 %; overload hours 43 -> 5 with 600 kWh flex |
| Statens vegvesen | Same 60 MNOK: 3.1 -> 5.4 avoided accidents (5 y) vs black-spot list |
| Statsbygg | Same 120 MNOK: 3.4 -> 7.1 GWh/yr saved vs worst-first |
| Siemens | Alarm lead time 43 h -> 169 h, no false alarm events |
| Grieg | 7 % less fuel on the voyage with 6 h total slack |
| Glitre Nett (choices) | 60 scenarios: flex contract cheapest (0.45 MNOK/yr), beats reinforcement in 83 % of scenarios |
| Statens vegvesen (winter) | Plough routes: 19 % fewer km; priority plan clears A roads in 2.6 h vs 3.4 h today |
| Grieg (offshore) | PSV, 80 winters: weather-aware speed saves 4.8 t fuel per voyage, same on-time rate as full speed |

These numbers come from synthetic data and show the method. Never present them as company
results; every output carries `data_source`.

## Borrowed from offshore_simulations

`src/nbd/vendor/offsim/`: PSV wave-height bands (Gribkovskaia 2022), BarentsWatch AIS client, Entur client,
AIS processing. Plus the patterns: Monte Carlo with common random numbers, OR-Tools routing, live probes,
and GitHub Actions as the network arm. Re-sync with `tools/sync_offsim.sh`.

## GitHub layer

| Workflow | When | Does |
|---|---|---|
| `ci` | every push / PR | tests on Python 3.11 to 3.13, offline demos, MCP smoke test |
| `fetch-data` | daily + manual | live API pulls + Brønnøysund enrich, published as release `data-latest` |
| `live-check` | weekly + manual | probes every source, opens an issue when one breaks |

Secrets to add (Settings, Secrets and variables, Actions): `FROST_CLIENT_ID`,
`BARENTSWATCH_AIS_CLIENT_ID`, `BARENTSWATCH_AIS_CLIENT_SECRET`; variable `ENTUR_CLIENT_NAME`.

## Layout

See [ARCHITECTURE.md](ARCHITECTURE.md). Resume state for multi-session work:
[STATE.md](STATE.md). Table playbook: [docs/PLAYBOOK.md](docs/PLAYBOOK.md).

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
25 tools) and CLI (`nbd`) drive the same engine. Rust kernels (PyO3) are
planned accelerators behind the same contracts, after profiling.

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
