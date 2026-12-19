# Roadmap: close the loops and strengthen the engine

Date: 2026-12-15
Event: NORA Problem-Solving Day, 2026-12-16
First reader: Codebuff / Freebuff

## Diagnosis

The engine can already refuse a bad number. It cannot yet prove a good decision.
Two independent reviews agree on the scores:

| Area | Score | Reason |
|---|---|---|
| Decision framing and gates G0-G6 | 9/10 | "No gate, no number" is real discipline. |
| Offline and provenance design | 8/10 | Live, cache and synthetic labels work. The fallback chain is clear. |
| Connected data | 7/10 | Real public hooks exist. Internal company data is still mostly missing. |
| MCP, CLI and control plane | 7/10 | Clean surface, but it is local and read-heavy. |
| Production infrastructure | 3/10 | Single process, file cache, no database, auth, queue or monitoring. |
| Company data and measured value | 3/10 | Most company inputs are synthetic. No signed pilot or before/after result. |

Overall: 6.5/10 as a build-day prototype, 3.5/10 as production infrastructure,
9/10 for the core idea. The main risk is that the demo looks more production-ready
than it is. Four of six companies still depend on synthetic internal data.
Keep the synthetic labels loud.

OSM slice S2 (2026-12-15, branch `build/osm-twin`) is built beside the gates.
It extracts a real dated Overpass graph for Molde, routes Molde centre to the
Furneset ferry terminal over OSM road and ferry ways, writes transient state
rows and renders two SVG plates. PBF ingest, an Entur timetable join and a
buffered OSM bay mask are built. A trial `vegvesen_winter --osm` run passes 7/7
gates with the graph as a `cache` input. The flag is off by default. It is not
company evidence. See [docs/OSM-TWIN.md](OSM-TWIN.md).

## Implementation status (2026-12-15)

Loop 1 (data) is closed at the boundary: every connector has a Pandera contract,
a UTC-timestamped Parquet snapshot store and schema drift alerts (`nbd contracts`).
Loop 2 (decision) has its return path: `decisions.py` and `nbd decision` store the
gated choice, owner, review date, real outcome and measured regret.
Loop 3 (eval) is closed for the synthetic winter benchmark: `nbd backtest` and
`.venv/bin/python -m evals.backtest` run all nine workflows, publish regret and calibration
in `out/evals/` and `docs/BACKTEST.md`, and gate CI. The benchmark is labelled
synthetic; replace it with real winter data when a pilot provides it.
Loop 4 (agent) already has cited run tools; Loop 5 (company) waits for a real pilot.

## Operating rules

1. Keys before code. Frost and BarentsWatch secrets unlock live Glitre temperature
   and Grieg AIS. No new tool beats a live source.
2. One MCP gateway, not many servers. If an agent cannot cite the run, it does not
   speak the number.
3. Every decision number carries a `run_id` and provenance. A refused run returns
   no KPI numbers.
4. Simplicity first. Cron and files before Airflow. The data engine is: scheduled
   fetch -> Parquet or DuckDB -> data contracts -> cache with timestamps.
5. Stop adding tools. Close loops. Gates stay on.
6. Keep synthetic labels visible. A method demo is not a company result.

## The five loops

### 1. Data loop

Connector -> Pandera contract -> cached Parquet -> label -> drift alert.

- Close it by: adding schema contracts, timestamped Parquet cache, and drift alerts.
- Keys first: Frost and BarentsWatch AIS. Two clicks unlock Glitre temperature
  and Grieg AIS.
- Done when: a changed source fails the contract loudly, and an offline run reads
  timed cached data with the same labels.

### 2. Decision loop

Elicit -> baseline -> model -> optimise -> gate -> brief -> regret at review date.

- The missing part is the return path. Close-loop regret is a demo today. It
  becomes evidence when the review date, real outcome and regret are recorded.
- Done when: each workflow can store a decision, its owner, its review date and
  the measured result.

### 3. Eval loop

Golden dataset + backtest + calibration per workflow + CI eval gate.

- Tests check code. Evals check decisions.
- Backtest every workflow on last winter. Publish regret and calibration next to
  the demo.
- Done when: each workflow has a fixed golden dataset, a backtest report and a
  calibration check that CI runs.

### 4. Agent loop

One MCP gateway: run workflows, fetch runs, compare runs and explain one KPI.
Every answer carries provenance and `run_id`.

- Tonight: `run_workflow`, `get_run`, `list_runs`, `compare_runs`, `explain_kpi`.
- Later: `probe_source`, `validate_dataset`, `decision_card`, `elicit_decision`,
  `open_pilot`.
- MCP resources: the ledger and `report.json`.
- Done when: no agent path can speak a workflow number without a cited `run_id`.

### 5. Company loop

One company, one decision, one dataset, one sign-off.

- Private branch per company. Their data sample stays on the branch. Gates stay on.
- 48-hour half-page offer. Scorecard at 4 to 6 weeks.
- Measure saved hours, cost or risk. Name one owner.
- Done when: one company signs, and a second company onboards with only a new
  adapter and no new engine code.

## Per-company live feeds

| Company | Live feeds to wire | First value |
|---|---|---|
| Grieg | AIS + MET ocean forecast + bunker price | Fuel and speed plan with live vessel and weather data. |
| Siemens | Historian or OPC UA export + anomaly eval harness | Anomaly lead time scored on their own sensor history. No new model first. |
| FUSen | PVGIS + Elhub meter data + spot price | Battery sizing on real customer load. |
| Statsbygg | Enova energimerke + FDV/BIM | Retrofit portfolio on real buildings and labels. |
| Glitre | AMS/SCADA + Frost + NVE | Feeder load, temperature and grid data on one timeline. |
| Vegvesen | NVDB 540/570 + Trafikkdata | Risk and AADT join, traffic points and hourly counts. |

Vegvesen status: NVDB 540 and 570 are wired in commit `042ea26`. Trafikkdata
points are wired for the winter workflow. Hourly traffic is parked until it has
its own label, synthetic fallback and fallback test.

## Freebuff task list, in order

### Tier 0 - Tonight, 2026-12-15 (event is tomorrow)

1. Refresh PR #36 description. Remove the stale "NVDB 570 accidents/speed/AADT"
   line. Add the 540 traffic join, the MCP run gateway, the test count and the
   limits.
2. Expose runs in MCP. Add `run_workflow`, `get_run`, `list_runs`, `compare_runs`
   and `explain_kpi`. Each returns `run_id` and provenance. Route `solve_<name>`
   through the same gated runner. Update the MCP count from 25 to 30.
3. Hourly traffic gate check. Add it only if Trafikkdata is wired to a workflow
   and it has its own label, synthetic fallback and fallback test. If not, park it.
4. OSM roads. The slice and trial workflow flag are built. Keep the flag off by
   default. Do not change default routing the night before the event.
5. Review commit `042ea26` and CI. Check the 540 and 570 join, fallback labels and
   tests. Confirm all CI checks pass.
6. Offline rehearsal. Run `pytest -q` and `NBD_OFFLINE=1 nbd demo all`. Run
   `NBD_OFFLINE=1 nbd workflow all` when time allows. Confirm all nine workflows
   pass 7/7 gates.
7. Merge decision. Merge PR #36 only after the final commit passes CI and the PR
   description is current.
8. Freeze code. No new features after the rehearsal.

Do not start tonight: production database, queue, auth, observability, hosted
MCP, OSM graph, or new data sources. That is network-arm and pilot work. Building
it now is architecture cosplay.

### Tier 1 - Pilot tier, after the event

9. Set `FROST_CLIENT_ID` and `BARENTSWATCH_AIS_CLIENT_ID/_SECRET`. Run `nbd probe`
   and `nbd prefetch` live. Confirm Frost temperature and AIS are real, not cache
   or synthetic.
10. Add Pandera data contracts for each connector output and a timestamped
    Parquet cache. Add drift alerts when a contract changes.
11. Add shared sources: SSB, Kartverket and Geonorge, NVE, MET Norway NORA3,
    ENTSO-E, Kystverket historical AIS and OSM roads.
12. Add per-company adapters:
    - Grieg: noon reports, fuel logs and weather routing.
    - Siemens: historian CSV or Parquet, CMMS work orders and alarm logs.
    - FUSen: AMS meter files and grid tariffs.
    - Statsbygg: building stock, energy labels, meter data and IFC/BIM.
    - Glitre: AMS/SCADA, outage logs, KILE costs and NVE grid data.
    - Vegvesen: Risikokurve export, bridge and tunnel types 60 and 581, road
      weather and hourly traffic.
13. Add decision evals. One golden dataset per workflow. Backtest last winter.
    Publish regret and calibration next to every demo. Add a CI eval gate.
14. Add the return path for decisions. Store the choice, owner, review date and
    measured result. Compute closed-loop regret when the review date arrives.
15. Add the next MCP tools: `probe_source`, `validate_dataset`, `decision_card`,
    `elicit_decision` and `open_pilot`. Add MCP resources for contracts and the
    ledger. Keep one gateway.
16. Start one company pilot. One company, one decision, one dataset, one sign-off.
    Private branch, company data sample, gates on, 48-hour half-page offer.
17. Measure the pilot at 4 to 6 weeks. Publish a scorecard: saved hours, cost or
    risk. Keep every synthetic label visible.

### Tier 2 - Production tier, only when a company pays

18. Move runs and evidence to Postgres or TimescaleDB. Use Parquet plus DuckDB
    for analytics and object storage for artifacts.
19. Add a worker queue for workflow runs. Keep the same `run_workflow` contract.
20. Put the web UI behind FastAPI or a stable proxy with login, roles and audit
    logs. Add company scopes and row limits.
21. Move MCP from stdio only to Streamable HTTP with OAuth or API keys, audit
    logs and rate limits. Add adapters for Postgres, DuckDB, SharePoint, Teams or
    Slack and read-only CMMS or historian access when the company allows it.
22. Add OpenTelemetry, Prometheus, Grafana and Sentry. Add data quality checks,
    live API contract tests, and MLflow or DVC for reproducibility.
23. Put PDF briefs through Typst or Quarto. Keep the self-contained HTML brief
    as the offline fallback.

## Success criteria

- Tonight: 30 MCP tools. The five run tools return `run_id` and provenance.
  `solve_<name>` returns gated numbers. All tests pass. `NBD_OFFLINE=1 nbd demo all`
  passes. PR #36 description is current. PR #36 is merged only after green CI.
- Pilot: Frost and BarentsWatch AIS are live. Each connector has a data contract
  and a drift alert. Each workflow has a backtest with regret and calibration.
  One company signs a pilot. A second company onboards with only a new adapter,
  no new engine code.
- Production: only after a company pays. Auth, audit, queue, database and
  observability are in place. No production claim before then.

## Parking lot

- OSM road graph join: slice S2 exists on `build/osm-twin` (Molde graph, PBF ingest,
  Entur join, bay mask, transient state, plates, trial `vegvesen_winter --osm`).
  Pilot work still open: NVDB reference matching, live Entur check, real water polygon
  and turn-by-turn VRP routing. See [docs/OSM-TWIN.md](OSM-TWIN.md).
- Hourly traffic join: parked. The connector exists, but it has no synthetic
  fallback, no workflow join and no fallback test yet.
- Production infrastructure: only when a company pays.
- New MCP servers: never. One gateway.
- New tools before live data and evals: no. Close the loops first.
