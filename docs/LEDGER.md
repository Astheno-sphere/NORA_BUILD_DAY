# Reality Ledger

Every module is tagged by where its numbers come from. Rows marked `mixed` name the
real or cached inputs and the synthetic inputs that remain. Update this file in the
same PR that changes a module's data source; gates read it (G4 provenance).

| Module | Tag | Source / note | Cut date |
|---|---|---|---|
| connectors/prices (hvakosterstrommen) | live-real | Verified live 2026-12-15 from workspace (hourly NO1 prices; workflow windows cached) | — |
| connectors/pvgis | live-real | Verified live 2026-12-15 (336 hourly rows); UTC floor fix for autumn DST fold | — |
| connectors/nvdb | live-real | Verified live 2026-12-15: NVDB v4 types 570 and 540, keyless with X-Client; returns capped Molde extracts (500 accidents 1996-2006, 118 traffic volume objects) | — |
| connectors/trafikkdata | live-real | Verified live 2026-12-15: 537 traffic registration points in county 15 (GraphQL) | — |
| connectors/frost | synthetic | Needs FROST_CLIENT_ID (not set); now reads a cached Frost response offline or without a key | 2026-12-12 |
| connectors/barentswatch (AIS) | synthetic | Needs BW_CLIENT_ID/SECRET (not set); live pull writes a normalized AIS cache reused offline | 2026-12-12 |
| connectors/entur | live-real | Default client name `astheno-nbd` returned 10 departures live 2026-12-15; not used by a workflow | — |
| connectors/brreg | live-real | Verified live 2026-12-15 (STATSBYGG record); used by companies enrichment, not a workflow | — |
| connectors/ssb (PxWeb 07459) | live-real | Keyless; verified live 2026-12-15 (Molde population 33291, 5 yearly rows); contract + probe; not used by a workflow yet | — |
| connectors/kartverket (Geonorge) | live-real | Keyless stedsnavn + adresser; verified live 2026-12-15 (Molde place/address hits with lat/lon); contracts + probe; not used by a workflow yet | — |
| connectors/met_locationforecast | live-real | Keyless api.met.no compact, identifying User-Agent; verified live 2026-12-15 (86 steps, Molde); contract + probe; forecast, not Frost observations | — |
| engines/forecast | mixed | GBM + seasonal-naive baseline; temperature/price inputs can be real, load series still synthetic | — (method) |
| engines/optimise (HiGHS) | mixed | Solver real; inputs vary by workflow (some real/cached, some synthetic) | — (method) |
| engines/regret (closed-loop) | mixed | Ladder runs on real/cached prices and synthetic load; not a company result | — (method) |
| engines/verdict (sweep/lookup) | mixed | Sensitivity surfaces re-run each workflow; labels follow its inputs | — (method) |
| solutions/fusen | mixed | PVGIS + spot prices live/cached; building load synthetic | — |
| solutions/fusen_install | synthetic | Seeded sites, waste streams, movement sample, sensor check and costs; no FUSen site records or video | — |
| solutions/glitre | mixed | Temperature (Frost key/cache) + prices live/cached; load synthetic; closed-loop rewired 2026-12-04 | — |
| solutions/glitre_choices | mixed | Reference-week prices live/cached; winter weather from Frost (Drammen week 2026-01-12) when live/cached, else synthetic; load and cost assumptions synthetic | — |
| solutions/vegvesen | mixed | NVDB 570 accidents and speed limits + NVDB 540 traffic volumes (AADT) joined by road, stretch and metre interval live/cached; unmatched or missing 540 falls back to seeded synthetic AADT; length, curvature, ice days, costs synthetic | — |
| solutions/vegvesen_winter | mixed | Trafikkdata point locations live/cached; lengths and priority synthetic; road graph still owed | — |
| solutions/statsbygg | mixed | Mean day-ahead price live/cached; building portfolio synthetic | — |
| solutions/siemens | synthetic | No matching open connector; needs historian export (tag, time, value) | — |
| solutions/grieg | mixed | AIS median speed live/cached when keys or AIS cache exist; legs and fuel curve synthetic | — |
| solutions/grieg_offshore | mixed | AIS median speed live/cached when keys or AIS cache exist; wave scenarios and voyage model synthetic | — |
| report gates G0-G6 | live-real | In main since e9f32fc, CI green 3.11/3.12/3.13 | — |
| decision card + elicitation | live-real | In main since e9f32fc | — |
| MCP server (31 tools) | mixed | Wraps the same mixed-label demos; run tools return run_id and provenance, refused runs return no KPI numbers | — |
| data contracts + Parquet cache + drift | live-real | Every connector frame passes a Pandera contract, lands in a UTC-timestamped Parquet snapshot and records drift on schema change; labels unchanged | — |
| last-winter backtests + CI eval gate | synthetic | Seeded synthetic 2025-12-01 winter benchmark for all 10 workflows; regret and calibration are method checks, not company evidence | — |
| decision ledger | live-real | Stores only gated runs with choice, owner, review date and measured outcome; regret method is counterfactual or plan forecast | — |

Rule: a number may be spoken at a table only if its module is `live-real`
or `cached-real` AND its run passed gates G0-G6 with a run_id.

## Verified live state (checked 2026-12-15)

From the workspace on 2026-12-15 (`nbd prefetch` and `nbd workflow all` live):

- Live OK: spot prices, PVGIS, NVDB 570 and 540, Trafikkdata points, Brreg, Entur.
- Synthetic fallback because keys are unset: Frost temperature, BarentsWatch AIS.
- All 9 existing gated workflows passed 7/7 gates live: fusen, glitre, glitre_choices, vegvesen,
  vegvesen_winter and statsbygg mixed; siemens, grieg and grieg_offshore synthetic.
- fusen_install added 2026-12-16 as a synthetic-only method demo; it passes 7/7 gates offline.
- With the warmed cache and `NBD_OFFLINE=1`, the same 6 workflows use cached inputs and
  all 9 still pass 7/7 gates. On an empty cache, all 9 fall back to synthetic and pass.

## Earlier live state (checked 2026-12-05)

fetch-data run 47348220726 (schedule, 2026-12-04 19:23 IST, main e9f32fc,
succeeded in 1m 11s). Per-connector table from the run summary:

| Connector | Status |
|---|---|
| SSB | OK |
| Norges Bank | OK |
| Statens vegvesen | OK |
| Entur | OK |
| Met Norway | -- |
| Kartverket | OK |
| LREG | -- |
| Brønnøysund | OK |

Release data-latest: nbd-cache.tar.gz 293 KB, sha256
5c88295f93e12426693c2da989c86b91a4a58a53e4fff196d295aef62ecc00b7.
6 of 8 connectors answered live; Met Norway and LREG did not (Frost secret
not yet set is the likely cause for Met Norway). The prefetch table lives
only in the run step-summary today; publishing it as a release asset is the
next fix so the ledger is machine-readable.
