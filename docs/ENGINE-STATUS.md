# Historical audit before integration · 26 December 2026

This snapshot predates the correction to the FUSen decision ledger and test fixtures. See the [programme](PROGRAMME.md) and latest CI for subsequent work.

**Engine runs. Data still has holes. No robot gets the keys.**

Checked [main at 00619fc](https://github.com/Astheno-sphere/NORA_BUILD_DAY/tree/00619fc71f7b0fd95d79bc08bb9d7833269d5c9b) and [draft #53 at 8cd0908](https://github.com/Astheno-sphere/NORA_BUILD_DAY/tree/8cd0908f5213d57b14bdb1bfc0bd8c8005f23890). This inventory covers the ten registered workflows, four draft studies, and gaps found in the code, roadmap, tool catalogue and study notes. A missing item means no working path was found in that scope. No fresh simulations or browser tests.

## Built and exercised

- [Last merged PR](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/runs/50636483992) passed on Python 3.11, 3.12 and 3.13. Install, compile, tests, offline demos, synthetic benchmarks and MCP tool listing went green. No separate run showed up for the merge SHA. No claim that every live feed or screen works.
- Ten workflows. Six industry cases. Routes, safety budgets, solar storage, installation waste, grid peaks, grid investment, building retrofits, machine alarms and two vessel speed problems.
- Local CLI, browser server and MCP gateway share the engine. Solver code exists. Source labels exist. Reports can be refused. Result hashes can be checked.
- Seven gates check the decision card, baseline, feasibility, evaluation, provenance, offline brief requirements and sensitivity. They check different things. None proves field performance.
- Decision ledger stores choices, owners, review dates and later results. Someone must still supply the result. No counterfactual? Then the engine compares against the plan.
- [Molde scene](OSM-TWIN.md) has an OSM graph, A* routing, ferry geometry, state snapshots and a canvas fallback. The scene and the winter fleet solver are separate paths.

## How parts fit

`cli.py`, `web.py` and `mcp_server.py` take requests. `system.py` loads a problem contract and selects a solution. Connectors supply live, cached or synthetic inputs. Shared engines forecast, simulate or optimise. The runner compares alternatives and checks the result. Pass gets a report. Failure gets a reason. The decision ledger can record what happened later.

The draft adds another route. `/workspaces` calls `/api/experiment`. Four study modules return model output and audit notes. Arithmetic screens run before display. The browser can save a private JSON packet. A local registry can index it. Separate route. Separate checks. No authority to overturn a refusal.

## Half-built or blocked

**[Draft CI failed](https://github.com/Astheno-sphere/NORA_BUILD_DAY/actions/runs/52011939595)** on all three Python versions. Installation and compilation passed. Two pytest failures blocked later demo, evaluation and MCP steps.

|Break|What happened|
|---|---|
|[Decision test](https://github.com/Astheno-sphere/NORA_BUILD_DAY/blob/8cd0908f5213d57b14bdb1bfc0bd8c8005f23890/tests/test_decisions.py) · test_record_decision_and_plan_regret|Test still requests saving_nok_per_year_est. Draft removed that claim.|
|[Sensitivity test](https://github.com/Astheno-sphere/NORA_BUILD_DAY/blob/8cd0908f5213d57b14bdb1bfc0bd8c8005f23890/tests/test_science_workflow.py) · test_surface_uses_actual_non_swept_parameters|Test double returns only the old annual key. Draft reads net_saving_nok_window.|

Update consumers and test fixtures to use the correct period and units. Keep historical records distinguishable. Never rename a yearly value into a window value.

|Area|Main has|Draft adds|Still missing or incomplete|
|---|---|---|---|
|Winter|Sector, distance and priority plans. Truck, duplicate, coverage and shift checks. OSM mode still connects midpoints. Twice segment length for service. One speed.|Eight policies, hourly surface and salt model, directed depot trips, fleet failure replay, local OSM and MET input options.|No certified network. OSM adapter assumes ordinary roads, empty turn bans and no protected zones. Verified restrictions, structures, signed priorities, depot and service widths need import. Hourly depot loops cannot chain jobs across hours. No reload queue, relief drivers, city-scale partitioning or joint route and dose optimisation.|
|Road physics|No field treatment model in main.|Snow, water, salt, ice, runoff and friction proxies. Three-step dose search. Robust case uses three temperature shifts.|No calibrated pavement heat model, measured friction, chemical response, runoff fate or validated refreeze probability. MET input assumes zero radiation and fixed traffic. No operational treatment thresholds.|
|GIS and transport|Graph, map and timetable code.|Small directed service sample and optional local layers.|No complete NVDB-to-OSM reference match, full turn-by-turn fleet routing on main, verified live ferry check, surveyed water polygon, production map tiles, comprehensive label tests or proven city-scale replay.|
|Safety|Capped accident extract, partial traffic matching, Poisson model, fixed shrinkage and common assumed effect.|Held-out year, NB2 model, gamma-Poisson shrinkage, severity, spatial residual statistic, sampled treatment effects and constrained allocation.|No automatically complete zero-crash inventory, audited geometry and exposure history, per-site eligibility, causal effect estimates, coefficient uncertainty, validated spatial corrections or multi-region validation. Lower-tail scores are marginal. No portfolio tail-risk guarantee.|
|Solar|Real LP. June 2023 PV meets June 2026 prices. Synthetic load. Annual extrapolation from a short window.|Aligned window, wear charge, annual customer CSV, heuristic dispatch, lifecycle finance and design grid.|No automatic utility feed, invoice-grade tariff engine, surveyed shading, validated cell physics, full yearly redispatch after ageing, joint demand/weather/price uncertainty or globally optimal investment. Annual heuristic and short LP have different baselines.|
|Installation|Synthetic movements, waste, quality gate and gain-share. Legacy verified_saving_nok is modelled.|Team trials, shared crane, queues, staging search, movement density, material and rework views.|No real work orders, BOM, weighed waste, measured movement, consented sensor pilot, validated ergonomics or collision planning. Greedy schedule. No payroll or causal productivity proof.|
|Glitre Nett|Synthetic feeder demand and flexibility scenarios.|No dedicated company study.|No metered AMS/SCADA history, verified feeder topology, outage and KILE calibration, NVE grid integration or operational grid controls.|
|Statsbygg|Retrofit portfolio with modelled buildings.|General geometry helpers only.|No property inventory, energy labels, building meter integration, surveyed IFC model or calibrated building simulation.|
|Siemens|Synthetic degradation and alarm examples.|No dedicated company study.|No historian ingestion, machine tags, work orders, alarm logs, live industrial telemetry or measured failure lead times.|
|Grieg|Speed planning, optional AIS speed reference, simulated voyages and waves.|No dedicated company study.|No ship noon reports, calibrated fuel logs, historical voyage reconstruction, NORA3 weather integration or validated offshore weather routing.|

## Missing shared systems

- **Data.** Live keys and source availability vary. No complete raw-provider replay guarantee. Hourly traffic connector lacks a full winter join. DATEX, Copernicus, Geonorge, NVE, ENTSO-E, NORA3 and historical AIS coverage remain incomplete or catalogue-only. No authorised company dataset for each workflow.
- **Science.** Seeded benchmark exists. Independent field replication, unit sign-off, pre-agreed error limits, signed pilots and measured follow-up scorecards are still owed. A hash proves file consistency only.
- **Interfaces.** Draft charts, maps, exports and private replay code exist. No browser acceptance evidence for all screens, universal cross-filtering, persistent multi-user scenario history or closed-loop automatic recalibration. Browser finance and legacy lab exports do not share the full study replay contract.
- **Optional tools.** Draft has import checks, Python helpers and host-supplied renderers. No certified installation matrix. No turnkey BIM workflow. IFC roof IDs, 3DM meshes, Blender conversion and external Grasshopper calls need local setup. PyMC, SALib, Optuna, Pyomo, SimPy and pvlib helpers do not automatically replace the default engines.
- **Agent tools.** No dedicated MCP probe_source, validate_dataset, decision_card, elicit_decision or open_pilot tools found. No complete ledger/report resource layer. No hosted MCP access with OAuth, tenant audit and rate limits.
- **Deployment.** Local files, a run lock and optional POST token exist. Missing production worker queue, tenant isolation, user roles, full audit trail, shared Postgres/TimescaleDB run store, artifact service, managed retention, access review and incident monitoring.
- **Operations.** No deployed Prometheus/Grafana/Sentry stack, automatic experiment tracking service, complete live-provider contract suite, SharePoint/Teams/Slack workflow, managed CMMS bridge or automated Typst/Quarto reports. Draft SQLite, DuckDB, MLflow and tracing helpers cover only pieces.
- **Research shelf.** RoadSurf, SUMO, MATSim, QGIS, AMPL, SCIP, OpenMDAO, EnergyPlus, PyPSA, OpenFAST, OpenFOAM, ParaView, OPC UA and Docling appear in discovery or planning. Do not count them as runnable end-to-end integrations. Rust/PyO3 acceleration remains a proposal. See the [registry](../src/nbd/capabilities/registry.py) and [tool catalogue](TOOLS.md) for the wider list of alternatives.

## What goes first

1. Fix the two FUSen metric consumers. Run CI again.
2. Check one safe synthetic example and one refusal for each workspace. Check browser output against the exported rows.
3. Test one observed storm and one full customer year. Compare with real fleet logs and bills. Then run safety and crew pilots.
4. Publish measured error and limitations. Only then consider deployment.

Sources: [main workflow runner](../src/nbd/system.py), [decision ledger](../src/nbd/decisions.py), [roadmap](ROADMAP.md), [draft programme](https://github.com/Astheno-sphere/NORA_BUILD_DAY/blob/8cd0908f5213d57b14bdb1bfc0bd8c8005f23890/docs/PROGRAMME.md), [manual register](https://github.com/Astheno-sphere/NORA_BUILD_DAY/blob/8cd0908f5213d57b14bdb1bfc0bd8c8005f23890/docs/MANUAL.md), [verification runbook](https://github.com/Astheno-sphere/NORA_BUILD_DAY/blob/8cd0908f5213d57b14bdb1bfc0bd8c8005f23890/docs/RUNBOOK.md).
