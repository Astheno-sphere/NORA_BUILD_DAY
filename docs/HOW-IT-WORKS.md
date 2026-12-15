# How it works

## What this is, in plain words

A company describes a problem in ordinary language. The engine turns that
description into a decision you can check: it fetches real Norwegian data,
predicts what happens next, tries the options in simulation, picks the best
one under the company's real constraints, and refuses to show any number
that has not passed its gates. It runs on a laptop with no internet, because
the heavy work is done at home and cached.

Keywords: decision engine, operations research, robust optimisation,
closed-loop evaluation, regret, break-even analysis, Norwegian open data,
NVDB, Frost, AIS, MCP, offline-first, reproducible simulation.

## The pipeline, step by step

1. **Capture (Decision Card).** The company's own words go on a card: the
   decision, who decides, the options, the constraints. Six numbers are
   elicited at the table (feeder limit, budget, VOLL, and so on). Nothing is
   invented; missing numbers stay visible as placeholders.
2. **Fetch (L0 → L1).** GitHub Actions fetches live data at home
   (NVDB roads, Trafikkdata counts, Frost weather, PVGIS solar, spot
   prices, BarentsWatch AIS, Entur, Brønnøysund). Data enters only through
   Pandera schemas, so a changed API fails loudly. Fallback order is
   live → cache → synthetic, and every result is labelled with which one
   it used (`data_source`).
3. **Predict (L2).** A seasonal-naive baseline first, then a gradient-boosted
   model, then conformal intervals so the uncertainty is honest. The
   baseline is never skipped: if the model cannot beat it, the report says so.
4. **Simulate (L3).** The plan is replayed across many scenarios (weather
   years, demand classes) with common random numbers, so options are
   compared on the same futures, not lucky ones.
5. **Optimise (L4).** LP/MILP on HiGHS, CVRP on OR-Tools. The plan is made
   on the forecast, then paid for on the truth — that is the closed loop.
   The regret ladder compares oracle, model, naive and persistence, so you
   see what the forecast is actually worth in kroner.
6. **Gate (L5).** Gates G0–G6 check schema, baseline reproduction,
   feasibility, closed-loop honesty, provenance, offline readiness, and
   that a break-even surface actually straddles (a constant winner carries
   no information). If a gate fails, `report.json` is not written and the
   number does not exist.
7. **Deliver (L6).** A one-file HTML brief that renders in under 2 seconds,
   offline. At the table you look up precomputed break-even surfaces
   ("flexibility wins if reinforcing that feeder costs more than roughly
   10–14 MNOK — tell me your number"), never solve live. Within 48 hours
   the company gets a follow-up recomputed from the numbers they gave.

## How to use it

```bash
git clone https://github.com/Astheno-sphere/NORA_BUILD_DAY && cd NORA_BUILD_DAY
make setup && source .venv/bin/activate
nbd pull-data            # data cache built by GitHub Actions
nbd probe                # which external sources answer right now
nbd companies            # the six companies and their demos
nbd demo all             # six demos -> out/*.json + out/*.csv
NBD_OFFLINE=1 nbd demo all   # venue mode: no Wi-Fi needed
pytest                   # gates and engines, CI is the executor
```

From Claude (MCP, 30 tools): add `nbd-mcp` to your MCP config and ask in
plain language — "run the Glitre demo", "what does the regret ladder say",
"show the break-even surface". Every run tool returns `run_id` and provenance;
`explain_kpi` cites one number with its gates and input labels. See README for
the exact config.

Per company: `problems/*.yaml` is the contract (decision, decider,
baseline, options, scenarios, KPIs, pilot). `docs/LEDGER.md` says what is
real and what is still synthetic. `docs/TOOLS.md` maps every tool,
subtool, solver and simulator to its layer and where it runs.

## What is real today, and what is not

Real: the engine, the gates, the closed-loop regret ladder, the Decision
Card, the MCP server, CI green on Python 3.11/3.12/3.13, spot prices
verified live. Not yet real: most demo numbers still run on synthetic
data until `live-check` and `fetch-data` have run and the Frost and
BarentsWatch secrets are set. The ledger is the authority; anything still
synthetic on 12 Dec 2026 is cut from the pitch. One number to never quote
bare: the Grieg offshore 4.8 t/voyage is a perfect-foresight ceiling.

## Architecture

Interactive diagram: `docs/architecture.html` (source
`docs/architecture-candidate.json`, built with Archify). Three machines:
GitHub Actions is the network arm, the laptop is the offline venue
machine, the VM builds and verifies. Rust kernels (PyO3) are planned
accelerators behind the same contracts, after profiling.
