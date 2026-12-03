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

## Not yet verified
- [ ] Live endpoints: none reachable from the Claude workspace. First real check = run the fetch-data
      and live-check workflows on GitHub (Actions tab, Run workflow), or `nbd probe` on the laptop.
- [ ] NVDB v4 path, Trafikkdata field names, BarentsWatch paths (vendored code says UNVERIFIED LIVE too).
- [ ] Secrets not yet added to this repo: FROST_CLIENT_ID, BARENTSWATCH_AIS_CLIENT_ID/_SECRET.
- [ ] Glitre, Statsbygg, Siemens, Grieg facts blocks are empty: fill with sourced facts.

## Next
- [ ] Merge PR, run fetch-data once, then `nbd pull-data` here and rerun demos on live data
- [ ] Vegvesen: join NVDB accidents (570) + traffic (540) per stretch; real road graph (offsim roads layer)
- [ ] Grieg offshore: NORA3 Hs at real installations via fetch-data; fuel curve from AIS speeds
- [ ] Glitre choices: real KILE rates and reinforcement cost ranges
- [ ] One-page PDF per company (logo palette), printed for the tables
- [ ] Rehearse `NBD_OFFLINE=1 nbd demo all` the night before
