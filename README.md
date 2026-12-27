<p align="center"><img src="assets/logo.png" alt="NORA Build Day" width="460"></p>

# NORA Build Day

[![Main CI](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/workflows/ci.yml) · [Quick start](#quick-start) · [Workflows](#choose-a-workflow) · [Engine status](docs/ENGINE-STATUS.md) · [Contributor guide](#contribute-a-workflow)

**NORA Build Day is a Python engine for comparing industrial decisions under constraints.** It brings together ten research workflows across six Norwegian industry cases. You can run them from a terminal, a local browser or a Model Context Protocol (MCP) client.

Suppose a road maintenance team has five trucks and a limit on shift distance. A shorter plan looks attractive. Did it cover every segment exactly once? Did any truck exceed its limit? When would the last priority road be served? The winter workflow checks the assignments before comparing plans. It withholds unsupported comparisons when a plan is incomplete.

The same approach applies to battery dispatch, grid congestion, maintenance alarms and voyage planning. Each workflow defines a decision, compares alternatives and records where its inputs came from.

> **Research status**  
> The instructions below describe `main`. Public data can be mixed with synthetic inputs. A successful run establishes that the configured software checks passed. It does not establish realised savings, safe road conditions or company approval. The [industrial studies](docs/PROGRAMME.md) use a separate research pipeline and cannot authorise operational decisions.

## Industrial workspaces



[Programme and claim ledger](docs/PROGRAMME.md) · [Manual Intervention Register](docs/MANUAL.md) · [Optional adapters](docs/OPTIONAL.md) · [Verification runbook](docs/RUNBOOK.md)

Run `NBD_OFFLINE=1 nbd serve` in an installed checkout, then open [Industrial workspaces](http://127.0.0.1:3000/workspaces).

|Study|Question|Model notes|
|---|---|---|
|[Statens vegvesen · Winter](http://127.0.0.1:3000/workspaces#winter)|How does losing a truck change legal service, material use and missed trips under matched weather?|[Directed routing and salt balance](docs/WINTER-LAB.md)|
|[Statens vegvesen · Safety](http://127.0.0.1:3000/workspaces#safety)|Which treatments enter a constrained portfolio as budget or downside weight changes?|[Risk and uncertainty](docs/SAFETY-INSTALL.md)|
|[FUSen · Solar](http://127.0.0.1:3000/workspaces#solar)|How do annual hourly energy flows, wear and replacement costs affect sampled designs?|[Customer CSV and assumptions](docs/SOLAR-LAB.md)|
|[FUSen · Installation](http://127.0.0.1:3000/workspaces#install)|How do staging and sequencing affect team movement, crane queues and rework?|[Team simulation](docs/SAFETY-INSTALL.md)|


Save the private run JSON before leaving a study. It includes supplied inputs. Use the [replay instructions](docs/RUNBOOK.md) on the same revision. The studies supplement the ten standard workflows below.

## Quick start

Use Python 3.12 for a first checkout. The project declares Python 3.10 or later. CI targets 3.11, 3.12 and 3.13. Run from the repository root so the problem definitions and evaluation code are available.

```bash
git clone https://github.com/Astheno-sphere/NORA_BUILD_DAY.git
cd NORA_BUILD_DAY
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[all]"
export NBD_OFFLINE=1
nbd companies
nbd workflow vegvesen_winter
nbd serve
```

On Windows PowerShell use `.venv\Scripts\Activate.ps1` to activate the environment and `$env:NBD_OFFLINE = "1"` to select offline mode. Installation needs package access. The offline example can use cached or synthetic inputs without provider credentials.

Open [the local control plane](http://127.0.0.1:3000/). Select a workflow, inspect its source labels and open the run details. Stop the server with Ctrl+C. To use another port, run `nbd serve --port 3010`.

**What success looks like.** The workflow prints its run ID, gate count, data level and path to an HTML brief. A `REFUSED` result gives a reason and a run directory. Inspect the failed checks before changing inputs. The workflow command exits with status 1 on a refusal.

## Read a result

Start with `out/system/<run_id>/workflow.json`. Check the parameter values, input sources, sensitivity results and individual gates. For an accepted run, inspect the following files.

|File|Question it answers|
|---|---|
|`card.json`|What decision is being made and against which baseline?|
|`result.csv` when available|Which hours, segments or alternatives produced the totals?|
|`result.json` and `report.json`|What did the model compute and which metrics were published?|
|`brief.html`|What can a reviewer read offline?|
|`provenance.json` and `science.json`|Which sources and artifact hashes were recorded?|

Run `nbd verify-run RUN_ID` with the ID printed by the command to check stored integrity. The packet contains source metadata. Reproducing a live calculation also requires preserving the original provider data and software environment.

```bash
nbd system --json
nbd workflow vegvesen --json
nbd decision list
nbd backtest
```

The [decision ledger](src/nbd/decisions.py) can link an accepted run to an owner, a review date and a later observed outcome. Without a counterfactual, its regret measure is a shortfall against the plan. The [backtest suite](docs/BACKTEST.md) instead compares methods on a seeded synthetic benchmark.

## Choose a workflow

Run `nbd workflow NAME` using an identifier below. Each identifier links to its implementation. `nbd demo all` runs the underlying examples. `nbd workflow all` also applies the reporting gates.

|Industry case|Workflow|Decision|Important limitation on main|
|---|---|---|---|
|Statens vegvesen|[vegvesen_winter](src/nbd/solutions/vegvesen_winter.py)|Compare sector, distance and priority routes under shift limits.|Service distance and clearance time are estimates. There is no measured friction or treatment outcome.|
|Statens vegvesen|[vegvesen](src/nbd/solutions/vegvesen.py)|Choose a road safety portfolio within a budget.|The Molde accident extract is capped. Some traffic, road attributes and intervention costs are synthetic.|
|FUSen|[fusen](src/nbd/solutions/fusen.py)|Compare PV-only operation with battery dispatch and peak shaving.|Matched hourly window with synthetic load. Net savings cover that window only. The separate annual study can take meter CSV.|
|FUSen|[fusen_install](src/nbd/solutions/fusen_install.py)|Select waste and rework measures and explore a team incentive.|Sites and movement observations are synthetic. Savings are modelled and require field validation.|
|Glitre Nett|[glitre](src/nbd/solutions/glitre.py)|Forecast congestion and dispatch flexibility.|The feeder demand profile is synthetic.|
|Glitre Nett|[glitre_choices](src/nbd/solutions/glitre_choices.py)|Compare reinforcement, storage, contracted flexibility and waiting.|Load and cost scenarios need utility data.|
|Statsbygg|[statsbygg](src/nbd/solutions/statsbygg.py)|Prioritise building retrofits under a budget.|The property portfolio and retrofit assumptions are synthetic.|
|Siemens|[siemens](src/nbd/solutions/siemens.py)|Compare degradation warnings and false alarms.|The sensor history is simulated.|
|Grieg|[grieg](src/nbd/solutions/grieg.py)|Allocate voyage speed across legs under a schedule.|AIS can inform speed. Voyage legs and fuel curves are modelled.|
|Grieg|[grieg_offshore](src/nbd/solutions/grieg_offshore.py)|Compare offshore supply vessel speed policies under waves.|Wave scenarios and vessel performance need field validation.|

## How the engine fits together

```mermaid
flowchart TD
    A["CLI, web or MCP workflow request"] --> B["Decision contract and parameters"]
    B --> C["Workflow and input connectors"]
    C --> D["Forecast, simulation or optimisation"]
    D --> E["Baseline and sensitivity comparison"]
    E --> F{"Reporting gates pass?"}
    F -->|Yes| G["Run artifacts and offline brief"]
    F -->|No| H["Refusal with reasons"]
    G --> I["Decision record and outcome review"]
```

- [Connectors](src/nbd/connectors/) retrieve data and report whether it came from a live source, cache or synthetic generator. [Data contracts](src/nbd/contracts.py) handle validation and snapshots.
- [Problem definitions](problems/) describe the decision. [Solutions](src/nbd/solutions/) call shared [engines](src/nbd/engines/), including SciPy HiGHS optimisation and optional OR-Tools routing with a heuristic fallback.
- [The workflow runner](src/nbd/system.py) checks the decision card, baseline, feasibility, evaluation, provenance, offline report requirements and scenario sensitivity. [Scientific packets](src/nbd/science/workflow.py) support integrity checks.
- [The CLI](src/nbd/cli.py), [web server](src/nbd/web.py) and [MCP gateway](src/nbd/mcp_server.py) expose the engine. Direct solver calls and demos do not automatically produce a gated report.

## Use connected data and the Molde map

In a separate activated shell, allow network access and check which sources respond. On PowerShell use `Remove-Item Env:NBD_OFFLINE -ErrorAction SilentlyContinue` in place of `unset`.

```bash
unset NBD_OFFLINE
nbd sources
nbd probe
nbd prefetch
nbd contracts
```

Frost uses `FROST_CLIENT_ID`. See the [BarentsWatch guide](docs/BARENTSWATCH-AIS.md) for AIS credentials. Keep secrets and customer records outside version control. Use `NBD_CACHE_DIR` and `NBD_OUT_DIR` to change the default cache and output directories.

For the [Molde and Furneset road and ferry example](docs/OSM-TWIN.md), use the default output paths and run these commands in order.

```bash
nbd osm fetch
nbd osm slice
nbd workflow vegvesen_winter --osm
nbd serve
```

Open [the scene](http://127.0.0.1:3000/scene) or inspect [its JSON](http://127.0.0.1:3000/api/scene/molde). The page requests optional web renderers and includes a canvas fallback. The scene can follow stored OSM geometry. The winter workflow samples road edges and still estimates travel between service points. Keep those two results distinct.

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Use the API or MCP

With the server running locally, `GET /api/system` describes workflows and tools. `GET /api/runs` lists runs. To request a single gated workflow from another terminal, use the following example.

```bash
curl -sS -H 'Content-Type: application/json' \
  -d '{"demo":"vegvesen"}' http://127.0.0.1:3000/api/run
```

If `NBD_TOKEN` is set, supply its value in the `X-NBD-Token` header for POST requests. Keep the server on localhost. The token check alone does not provide tenant isolation.

For an MCP client, configure the installed `nbd-mcp` executable as a local stdio server with this checkout as its working directory. Start with `list_sources`, `run_workflow`, `get_run`, `compare_runs` and `explain_kpi`. Use `nbd capabilities --executable` to distinguish implemented discovery connectors from catalogue candidates.

## Telemetry / Abhinav visuals

Identity-locked GIS salting-readiness plates (Averoy base, Oslo and Bodo
in both telemetry and Abhinav poster grades) live separately from the
gated workflows: see [examples/telemetry](examples/telemetry/README.md),
the [identity lock](docs/TELEMETRY-GIS-IDENTITY-LOCK.md) and the
[playbook prompt](docs/NORA-PLAYBOOK-PROMPT.md) for reproducing them on
another machine or with another LLM/agent. Install with
`python -m pip install -e ".[viz]"`. Readiness order, not dispatch;
unwired sources (DATEX, Frost, R610, residual, ELRAPP) are labelled
missing on every plate.

## Contribute a workflow

1. Define the decision, owner, baseline and metric units in [problems](problems/).
2. Add a module exposing `run(**params) -> Result`. Register it in [solutions](src/nbd/solutions/__init__.py) and configure its metadata and sensitivity sweep in [system.py](src/nbd/system.py).
3. Label each input, document fallback behaviour and add feasibility checks. Include a test for a case where the system must withhold a claim.
4. Add a reproducible benchmark in [evals](evals/) and run the checks from the repository root.

```bash
python -m compileall -q src
python -m pytest -q
NBD_OFFLINE=1 nbd demo all
python -m evals.backtest
```

See [CI](.github/workflows/ci.yml), the [system guide](docs/SYSTEM.md), [architecture diagram](docs/architecture.html), [source ledger](docs/LEDGER.md) and [roadmap](docs/ROADMAP.md). Some planning documents describe earlier milestones. Use the registered workflow, current run record and [status inventory](docs/ENGINE-STATUS.md) to establish what is available.

## Origins

The project began at **Problem-Solving Day: AI Students Meet Companies**, organised by [NORA](https://www.nora.ai/) and Digital Norway in Oslo. The company names identify the research cases. They do not imply endorsement or deployment.
