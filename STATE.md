# Resume state

Update this at the end of every session so work restarts where it stopped.

## Done
v0 (2026-12-03, PR #1)
- [x] Environment, connectors with live -> cache -> synthetic fallback, engines, six demos, MCP, CLI, tests

v1 (2026-12-03, branch build/v1)
- [x] Borrowed from offshore_simulations@0ef8c0d: PSV bands, BarentsWatch, Entur, AIS (src/nbd/vendor/offsim)
- [x] Engines: ensemble (Monte Carlo, common random numbers, paired bootstrap CI), routing (OR-Tools CVRP
      + NN/2-opt fallback), weather (synthetic Hs, weather windows, wait-for-window)
- [x] Solutions: glitre_choices, vegvesen_winter (min-km and priority-first plans), grieg_offshore
- [x] Company database `src/nbd/data/companies.yaml` (facts with sources, hypotheses, questions) + Brønnøysund
      enrich into companies_registry.json; `nbd companies`
- [x] Connectors: brreg_lookup, barentswatch_ais, entur_departures; probes for 8 sources; `nbd probe`
- [x] MCP: 25 tools. CLI: demo, companies, probe, prefetch, sources, pull-data
- [x] GitHub: ci, fetch-data (release data-latest), live-check, dependabot, CODEOWNERS, templates, CLAUDE.md, AGENTS.md
- [x] Logo: assets/logo.svg/png, assets/mark.svg/png
- [x] 17 tests passing

v2 control plane (2026-12-15)
- [x] `system.py`: 48-tool catalog across L0-L6, architecture edges, gated workflow runner, snapshot and run history
- [x] `web.py` + `webui/`: `nbd serve` console with architecture, tool catalog, workflow runs, sensitivity surfaces, artifacts and live probes
- [x] CLI: `nbd system`, `nbd workflow [names] [--json]`, `nbd serve`
- [x] 9/9 workflows pass G0-G6 and write `out/system/<run_id>/` (report, brief, card, result CSV/JSON, workflow JSON)
- [x] `tests/test_system.py`: catalog, gated artifacts, unknown-demo refusal, HTTP API + artifact serving; 54 tests total
- [x] Live probe 2026-12-15: prices, PVGIS, NVDB, Trafikkdata, Brreg OK; Frost, Entur, BarentsWatch skipped (optional keys unset)
- [x] `docs/SYSTEM.md`: connections, gate rules, sensitivity grids, HTTP API, file map

v2.1 connector data in workflows (2026-12-15)
- [x] `provenance.py`: per-input live/cache/synthetic labels, run level live/cache/synthetic/mixed, legacy parser
- [x] Data wired where matching connectors exist: fusen PVGIS + prices; glitre Frost + prices; glitre_choices prices;
      vegvesen NVDB 570 accidents/speed/AADT; vegvesen_winter Trafikkdata point locations; statsbygg prices;
      grieg + grieg_offshore AIS speed (when keys or AIS cache exist); siemens stays synthetic (no matching source)
- [x] `report.json`, `brief.html`, workflow record and console inspector show a Data inputs table with per-input labels
- [x] Offline fallback kept: empty cache gives all-synthetic labels; gates G0-G6 conditions unchanged (G4 detail shows real-input count)
- [x] Connector fixes: PVGIS UTC floor across autumn DST fold; Frost cache read offline/no-key; AIS normalized cache;
      short in-process live memo stops duplicate fetches during sensitivity sweeps
- [x] `nbd prefetch` warms exact workflow windows (`WORKFLOW_WARM` in `cli.py`)
- [x] Verified live 2026-12-15: all 9 workflows pass 7/7 with 6 mixed labels; warm-cache offline all 9 pass 7/7
      with 6 cached-label runs; empty-cache offline all 9 pass 7/7 all-synthetic
- [x] `tests/test_data_wiring.py`: cached inputs into fusen, AIS cache into grieg workflows, Frost cache into glitre,
      PVGIS DST parsing; test suite now 58 tests

v2.2 Vegvesen traffic volumes (2026-12-15)
- [x] `nvdb_objects` flattens road location per vegsystemreference (`Vegkategori`, `Vegnummer`, `Strekning`,
      `Delstrekning`, `Fra meter`, `Til meter`, `Lengde`, `Kortform`); type 540 fallback returns shaped `synthetic.traffic_volumes()`
- [x] `vegvesen` joins NVDB 540 traffic volumes to NVDB 570 accident cells by road number, stretch and metre interval;
      `traffic_volume` is a separate input labelled live/cache/synthetic; unmatched 540 cells fill with matched median;
      missing/unmatched 540 falls back to seeded synthetic AADT
- [x] `nbd prefetch` warms the Molde 540 extract; `p_nvdb` probes types 570 and 540
- [x] `tests/test_data_wiring.py`: 540+570 cached join and 540-missing synthetic fallback tests added; test suite now 60 tests
- [x] Docs updated: `README.md`, `docs/SYSTEM.md`, `docs/LEDGER.md`

## Not yet verified
- [ ] Frost live and BarentsWatch AIS live: secrets not set here; both were tested through seeded cache files.
- [ ] Entur and Brreg connectors are live but no workflow uses them yet (no matching input need).
- [ ] Company data that needs internal exports remains synthetic: building load, AMS/SCADA, historian sensors,
      noon reports, measure catalogue, road graph, NORA3 wave hindcast.
- [ ] Glitre, Statsbygg, Siemens, Grieg facts blocks are empty: fill with sourced facts.

## Next
- [ ] Merge PR, run fetch-data once, then `nbd pull-data` here and rerun workflows on the pulled cache
- [ ] Vegvesen: real road graph (offsim roads layer)
- [ ] Grieg offshore: NORA3 Hs at real installations via fetch-data; fuel curve from AIS speeds
- [ ] Glitre choices: real KILE rates and SINTEF reinforcement cost ranges
- [ ] One-page PDF per company (logo palette), printed for the tables
- [ ] Rehearse `NBD_OFFLINE=1 nbd demo all` the night before
