# Reality Ledger

Every module is tagged by where its numbers come from. Anything still
`synthetic` on 12 Dec 2026 is cut from the pitch. Update this file in the
same PR that changes a module's data source; gates read it (G4 provenance).

| Module | Tag | Source / note | Cut date |
|---|---|---|---|
| connectors/prices (hvakosterstrommen) | live-real | Verified live 2026-12-04 from VM (hourly NO3 prices) | — |
| connectors/pvgis | synthetic | Probe keyless, never run live yet | 2026-12-12 |
| connectors/nvdb | synthetic | API needs X-Client header; Datakatalog 2.38 spec verified, live fetch unverified | 2026-12-12 |
| connectors/trafikkdata | synthetic | GraphQL schema valid, coverage filtering owed | 2026-12-12 |
| connectors/frost | synthetic | Needs FROST_CLIENT_ID secret (not yet set) | 2026-12-12 |
| connectors/barentswatch (AIS) | synthetic | Needs BARENTSWATCH_AIS_CLIENT_ID/_SECRET (not yet set) | 2026-12-12 |
| connectors/entur | synthetic | Defaults to client name astheno-nbd, never run | 2026-12-12 |
| connectors/brreg | synthetic | Keyless, never run | 2026-12-12 |
| engines/forecast | synthetic | GBM + seasonal-naive baseline on synthetic series | — (method) |
| engines/optimise (HiGHS) | synthetic | Solver real, inputs synthetic | — (method) |
| engines/regret (closed-loop) | synthetic | Ladder reproduced only in sandbox; repo CI green, numbers not yet run on real data | — (method) |
| engines/verdict (sweep/lookup) | synthetic | Break-even surfaces precomputed at home only | — (method) |
| solutions/fusen | synthetic | PVGIS + prices wiring owed | 2026-12-12 |
| solutions/glitre (+choices) | synthetic | Closed-loop rewired 2026-12-04; v1 KPIs superseded | 2026-12-12 |
| solutions/vegvesen (+winter) | synthetic | NVDB 570/540 join owed (denominator = 540) | 2026-12-12 |
| solutions/statsbygg | synthetic | Deliverable = evaluation design until real data | 2026-12-12 |
| solutions/siemens | synthetic | Deliverable = evaluation design until bench data | 2026-12-12 |
| solutions/grieg (+offshore) | synthetic | 4.8 t/voyage is a perfect-foresight CEILING, never quote bare | 2026-12-12 |
| report gates G0-G6 | live-real | In main since e9f32fc, CI green 3.11/3.12/3.13 | — |
| decision card + elicitation | live-real | In main since e9f32fc | — |
| MCP server (25 tools) | synthetic | Wraps synthetic demos until data lands | — |

Rule: a number may be spoken at a table only if its module is `live-real`
or `cached-real` AND its run passed gates G0-G6 with a run_id.
