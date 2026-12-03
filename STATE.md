# Resume state

Update this at the end of every session so work restarts where it stopped.

## Done (v0, 2026-12-03)
- [x] Environment: pyproject, Makefile, .env.example
- [x] Connectors with fallback live -> cache -> synthetic: spot prices, Frost, PVGIS, NVDB v4, Trafikkdata
- [x] Engines: forecast (naive + GBM), optimise (battery LP, knapsack MILP, speed LP), anomaly
- [x] Six solution modules, all run offline
- [x] MCP server (15 tools), CLI, 9 tests passing

## Not yet verified
- [ ] Live endpoints were written from public docs but could not be reached from the build
      environment. Run `nbd prefetch` on the laptop: anything printing `--` needs a fix.
- [ ] NVDB v4 path and property names (`nvdb_objects`) once a live response is seen.

## Next
- [ ] Glitre / FUSen: load real data, run a winter window too (peaks are in winter)
- [ ] Vegvesen: join NVDB accidents (570) + traffic volumes (540) per stretch, replace synthetic
- [ ] Grieg: fuel curve from AIS speed + a public noon-report sample
- [ ] One-page PDF per company for printing (oxblood / charcoal, Montserrat)
- [ ] Rehearse: `NBD_OFFLINE=1 nbd demo all` on the laptop the night before
