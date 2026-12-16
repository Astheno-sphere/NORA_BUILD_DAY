# Salting baseline — Statens vegvesen

Pain point (NORA table, 16 Dec 2026): establish salting/strøing distribution and a
baseline to save cost on 1.4 bn NOK salting alone; historical data + expenses;
optimisation rules supporting the contractor who must follow the manuals.

Code: `src/nbd/solutions/salting_baseline.py` · Tests: `tests/test_salting_baseline.py`
Run: `python -m nbd.solutions.salting_baseline`

## Formula
- Rule dose = manual floor (by road class) x weather factor (temp, precip)
  x bridge/tunnel uplift 1.25, capped 40 g/m2, never below floor.
- Event cost = tonnes x salt price + lane-km x spread cost.
- Baseline cell = cost/lane-km/event by road class x AADT band, median + P90,
  thin cells (n<10) labelled.
- Saving = baseline cost - actual cost at equal/better friction. No % promised;
  1% of 1.4 bn = 14 MNOK is arithmetic only.

## Before / after demo (synthetic ledger, 600 events, labelled)
Historical habit dose mean 21.9 g/m2 -> rule dose 21.0 g/m2;
cost 2,644,139 -> 2,601,802 NOK (-1.6% of demo); tonnes 748.9 -> 713.7;
floor violations 0. This proves the mechanism, not the saving. Real saving
needs one contract area's event ledger + manual version in force.

## Assumptions to replace with Vegvesen values
Salt price 1,200 NOK/t, spread 180 NOK/lane-km, manual floors A20/B15/C10 g/m2.
Each is a named parameter in `SaltingParams`, not buried in code.

## Pilot
48 h: baseline cells + over-dose gap for one contract area from their ledger.
6 weeks: rules table with clause citations, contractor one-screen, last-winter
replay, scorecard at equal friction.
