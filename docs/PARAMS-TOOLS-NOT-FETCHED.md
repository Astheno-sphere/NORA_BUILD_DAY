# Params / references / tools NOT yet fetched — system audit 2026-12-27
Scope: salting telemetry plates (Averøy/Oslo/Bodø identity-lock) + NORA registry.
Fetched+joined per OSM edge: OSM graph/buildings+height/levels/water/landuse/coast,
NVDB 540 AADT, 570 accidents+winter, 60 bridges, 581 tunnels, 105 speed, MET 24h.
Derived: dew point/spread. Partial: Kartverket DTM1 top-40 only, Trafikkdata point
locations only (no hourly volumes), graph edges kept but no route solver run.

## Missing — salting truth (why / key needed)
| Param/reference/tool | Why it matters | Access needed |
|---|---|---|
| DATEX II road-surface temp + friction proxy + station forecast | dispatch truth; air temp ≠ road temp, bridge decks freeze first | free Vegvesen account request (NLOD) |
| DATEX travel times / incidents / CCTV status | incident-aware routing, speed-drop detection | same DATEX account |
| Frost historical observations | backtest triggers vs real winters | FROST_CLIENT_ID/secret (exists in Actions secrets, not in VM env) |
| Open-Meteo ERA5 archive / Copernicus CDS | hindcast where Frost sparse | keyless non-commercial / free CDS account+key |
| Manual R610 / contract dose floors, clauses, response time, friction req | legal floor; repo A20/B15/C10 synthetic only | document ingestion, versioned rules (Docling/OPA candidate) |
| Residual salt / brine / plough state | dose = need − residual; without it over-salting invisible | contractor sensors / ELRAPP, pilot-gated |
| ELRAPP event ledger: stretch×event×dose×tonnes×cost | baseline + saving proof core | Vegvesen/contractor contract access only |
| Fleet/depot/hopper/shift/reload/failure | feasible routes, not readiness order | contractor data, pilot |
| Measured friction + outcome scorecard, complaints/inspector deviations | equal-friction saving claim | pilot instrumentation |
| Surface physics water/snow/ice mm, refreeze (RoadSurf-class) | trigger timing | model build + DATEX/Frost inputs |
| Weather ensemble / frost-risk probability + conformal interval | uncertainty on trigger | MET ensemble / MAPIE wiring |
| Trafikkdata hourly volumes + speed vs free-flow | exposure now, not AADT average | keyless GraphQL, adapter not built |
| Kartverket DTM1 per-edge (all edges, slope/shade/coast distance) | altitude frost pockets | keyless point API/WCS, only top-40 done |
| NVDB veglenke width/lane-km, contract priority class A/B/C | dose tonnes + priority truth | NVDB types not yet fetched |
| Vegvesen Ruteplan truck routing check | contractor route costing vs OSM | check dataut.vegvesen.no portal |
| Graph routing: depot loop, forbidden turns, sensitive areas (PyVRP) | route plan | tool candidate, not wired |

## Missing — other company lanes (registry, not fetched)
ENTSO-E Transparency (free token, email approval ≤3d — Glitre/FUSen market),
NVE HydAPI (free key — hydro/snow), NVE magasinstatistikk (keyless — reservoir),
Enova byggdata (Statsbygg), Copernicus Marine + MET NORA3 ocean (Grieg),
Kystverket historic AIS (application-gated), Sodir facility data (keyless).

## Missing — tools/architecture not wired
deck.gl/MapLibre in plates (canvas/matplotlib only; Cesium sample separate),
Cesium terrain mesh + building 3D tiles, PostGIS/DuckDB spatial store,
PyPSA/pandapower/pvlib (energy), AMPL academic (licence: no business gains CE),
Pyomo/CVXPY/SCIP solvers, SimPy/Mesa simulation, MLflow/DVC tracking,
OpenTelemetry/event-log observability, worker/VM plug-and-play manifests,
manuals-to-rules pipeline, recursive learning loop, Pareto + run-compare UI.

## Priority order
1. DATEX account (road-surface truth) 2. Frost key into env + ERA5 backtest
3. Trafikkdata hourly + DTM per-edge (keyless, adapter only)
4. R610/manual ingestion 5. ENTSO-E + HydAPI keys (approval lag, apply now)
6. PyVRP routing on joined graph 7. ELRAPP/fleet only with pilot.
