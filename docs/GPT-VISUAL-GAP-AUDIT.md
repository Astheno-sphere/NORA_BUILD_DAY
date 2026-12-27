# Honest audit — GPT improvements vs telemetry/Abhinav visuals
Date: 2026-12-27 · Code read: NORA_BUILD_DAY main `b51f50b`
Files read in full: `src/nbd/engines/winter_lab.py` (262 lines),
`src/nbd/engines/winter.py`, `src/nbd/solutions/vegvesen_winter.py`
(409), `salting_baseline.py` (225), `winter_evidence.py`,
`vegvesen.py`, `docs/WINTER-LAB.md`, `docs/SALTING-BASELINE.md`.
Visuals compared: Averøy/Oslo/Bodø telemetry plates + Oslo/Bodø
Abhinav posters, identity lock, playbook.

## Verdict first
No — the visuals do NOT show all GPT improvements. They show the
fetch layer (OSM per-edge + NVDB + MET + buildings) and a locked
readiness score with 8 static triggers. GPT's high-level work is
mostly *decision* machinery — policies, surface physics, fleet
routing, cost baseline, evidence gate, refusal — and almost none
of it is on the plates. The plates answer "where first, readiness
order". GPT's engine answers "which policy, what dose, which truck,
what cost/risk, feasible or refuse". That second half is missing
on screen. Why: plates were standalone place scripts with a
5/6-factor score, never calling `winter_lab` or the gated
`vegvesen_winter` workflow; the identity lock then froze panels
01–04; Abhinav restraint cut further. Panel 03 lists missing
*data*, but not missing *computed features already in code*.

## A. In GPT code, computable now, NOT in visuals
| # | Feature / param / factor (source) | On plate? | How to include |
|---|---|---|---|
| A1 | 8 dose policies: fixed, temperature, preventive, residual, forecast, mpc, robust, environment (`winter_lab.POLICIES`) | No — only 8 static triggers | Panel 05 POLICY LAB: 8-row table salt kg / risk / NOK / missed / frontier ★ |
| A2 | Surface state per edge×hour: salt g/m², water/ice/snow mm, friction μ, refreeze %, runoff kg (`surface()`, rows) | No | Panel 06 SURFACE: top-edge 24h spark-lines μ, salt, ice; map layer toggle friction/refreeze |
| A3 | Physics proxies: bridge −1°C, tunnel +1°C, solar +0.004·W, plough snow×0.2, melt, runoff >0.7mm wash-off, traffic decay exp(−0.0004·veh) | No (bridge trigger only) | Panel 06 footnote formula strip, labelled UNCALIBRATED PROXY |
| A4 | Dose request vs applied, residual target max(0,dose−salt), brine L/kg, sensitive-area cap 25% (environment) | No | Panel 05 columns request/applied/brine; map sensitive edges hatch |
| A5 | Fleet: trucks, shift_h, hopper_kg, brine_l, inventory kg/L, reload_min, service/travel km/h, fuel L/km, availability, bridge/tunnel access per truck | No | Panel 07 FLEET: per-truck jobs, hours, hopper left, reloads |
| A6 | Directed legal depot loop, forbidden turns, oneway, greedy earliest-finish, missed-job violations with reason | No — edges ranked, no route | Map: depot + route polyline per truck; Panel 07 missed count + first violation |
| A7 | Failure vs uninterrupted fleet delta (risk/hours/salt/missed/NOK), robust recourse, MPC 3-step tree, forecast σ, band 1.96σ, offsets ±1.65σ, risk_weight | No | Panel 05 failure-delta column; header σ + band; label Gaussian scenario |
| A8 | Pareto frontier (risk, NOK, salt_kg; missed=0 only), cost split salt/brine/fuel/driver with prices | No | Panel 05 frontier scatter (risk vs NOK, bubble=salt) + cost split bar |
| A9 | CVRP plans: sector baseline vs optimised vs priority A-first; route audit missing/duplicates/shift violations; A-road clearance hours; km saved %; ABSTAIN if infeasible (`vegvesen_winter`) | No | Panel 07 ROUTE AUDIT: 3 plans × feasible/unserved/longest shift/clearance; REFUSED state shown, KPIs withheld |
| A10 | Salt mass balance initial/applied/loss/remaining kg, loss_fraction, width, dose, residual, hopper deficit, route timeline start/finish/stop_order (`engines/winter.py`) | No | Panel 08 MASS: 4-bar balance + deficit flag; timeline scrubber in HTML |
| A11 | Baseline economics: 1.4 bn NOK budget, 1/3/5% scale arithmetic, floors A20/B15/C10, cap 40, uplift 1.25, weather_factor 1.0–1.8, event cost, baseline cells class×AADT-band median/P90/thin-cell (`salting_baseline`) | No | Panel 08 BASELINE: cells mini-table + scale arithmetic, labelled SYNTHETIC floors/prices, saving=null |
| A12 | Evidence gate: paired study ≥20 blocks, friction uncertainty bounds, t-bounds, max result `review_candidate` (`winter_evidence`) | No | Panel 08 EVIDENCE strip: blocks n/20, friction Δ bound, status; never "verified saving" |
| A13 | Safety model: NB2 empirical-Bayes shape, Poisson GLM (traffic/speed/curvature/tunnel/ice-days), benefit low/high, gain vs blackspot, budget remaining, zero-crash sample-bias warning (`vegvesen`) | Partial: accidents/AADT only | Panel 02 add EB benefit + low/high columns; footnote sample-bias |
| A14 | Gates G0–G6, RUN_ID, verify-run, provenance per KPI, science packet, refusal with KPIs withheld | No run binding on plate | Header gate strip: RUN_ID · gates x/7 · verify · data level; REFUSED = red strip, no KPI panels |
| A15 | Hourly weather rows incl. solar W/m² + traffic veh/h; dew proxy | Partial: MET summary, dew derived | Panel 01 hourly strip temp/precip/wind/solar/traffic; label solar/traffic source or MISSING |

## B. Designed, data still missing (panel 03 already lists most)
DATEX road-surface temp/friction, Frost/ERA5 history, R610/manual
dose floors + clauses, measured residual/brine/plough state,
ELRAPP event ledger, real fleet/depot, measured friction +
scorecard, Trafikkdata hourly volumes, DTM per-edge all edges,
NVDB width/lane-km + contract priority, weather ensemble.
These stay MISSING-labelled; A1–A15 must NOT hide behind them —
they are scenario-computable today with synthetic labels.

## C. Basic → high level, what GPT actually changed
Basic (16 Dec demo): road-name ranking, proximity+arterial score,
synthetic dose arithmetic, headline saving.
High level (b51f50b): refusal/abstain instead of fake comparison,
route audit independent of solver, salt mass balance + hopper
limits, 8-policy lab with surface physics + failure recourse +
Pareto frontier, NB2 EB safety with scenario bounds, baseline
cells + paired-evidence gate where saving stays null until
measured friction proves it. Claims got more honest, machinery
got deeper. Visuals captured the honesty labels, not the machinery.

## D. Visual upgrade spec (identity-lock v2, additive)
Keep panels 01–04 + map. Add right/bottom panels 05 POLICY LAB,
06 SURFACE/FRICTION, 07 FLEET+ROUTE AUDIT, 08 MASS/BASELINE/
EVIDENCE, plus header gate strip (A14). Map layers: score /
friction / dose applied / runoff / sensitive / truck routes.
HTML: hour scrubber 0–23, policy selector, hover edge shows
state row. Abhinav: do NOT cram — poster stays hero; add second
poster "policy + frontier" same data, or bottom strip with
frontier scatter + gate line. Same numbers both grades.

## E. Prompt upgrade
Playbook §1/§5/§6/§8 amended 2026-12-27: mandatory winter_lab +
vegvesen_winter + salting_baseline runs bound by RUN_ID, panels
05–08 required or explicitly NOT RUN with reason, whipster FAIL
if policy/fleet/cost/gates absent without label.
