# Last-winter backtests (decision evals)

Tests check code. These backtests check decisions.

Every workflow runs on a fixed synthetic last-winter benchmark (2025-12-01,
14-day windows or winter-week scenarios). The benchmark is seeded, so CI is
deterministic. All results are labelled **synthetic**: they are method checks,
not company evidence. When real winter data is connected, the same harness can
be rerun on that data.

Run the CI eval gate:

```bash
python -m evals.backtest
nbd backtest
```

The gate writes:

- `out/evals/backtest.json` — full records with baseline, chosen, oracle, regret and calibration.
- `out/evals/backtest.md` — one table for the demo folder.
- `out/evals/backtest_<workflow>.json` — one record per workflow.

CI runs `python -m evals.backtest` on Python 3.11, 3.12 and 3.13. The gate fails
if a workflow is missing, a value is not finite, regret is negative or above its
threshold, or calibration leaves its allowed band. Thresholds live in
`src/nbd/data/backtest_gold.json`.

## Definitions

- **Regret**: extra loss of the chosen decision against a named reference.
  - `oracle`: hindsight best decision on the same winter data (chosen cost minus oracle cost).
  - `baseline`: chosen plan against current practice. Positive means the chosen plan is better.
- **Calibration**: reliability of the workflow's prediction or plan on held-out winter data.
  Metrics differ by workflow and are named in every record.
- **Data label**: fixed to `synthetic` and printed next to every result.

## Offline results (2026-12-15)

| Workflow | Baseline | Chosen | Oracle | Regret (reference) | Calibration | Pass |
|---|---:|---:|---:|---|---|---|
| fusen | 102,437.46 NOK | 99,562.62 NOK | 98,504.64 NOK | 1,057.98 NOK (oracle) | saving ratio 0.813 (target 1.0 +/- 0.25) | yes |
| glitre | 182,831.36 NOK | 185,558.63 NOK | 142,215.12 NOK | 43,343.51 NOK (oracle) | conformal coverage 0.786 (target 0.90 +/- 0.15) | yes |
| glitre_choices | 3.2006 MNOK/yr | 0.4696 MNOK/yr | 0.3307 MNOK/yr | 0.1389 MNOK/yr (oracle) | holdout win share 0.30 (target 0.43 +/- 0.25) | yes |
| vegvesen | 6.3 | 6.0 | 7.5 | 1.5 accidents/5 yr (oracle) | accident rate ratio 1.000 (target 1.0 +/- 0.25) | yes |
| vegvesen_winter | 908.59 km | 746.39 km | 746.39 km | 162.20 km saved (baseline) | routes within shift 1.0 (target 1.0) | yes |
| statsbygg | 3.2689 GWh/yr | 7.3355 GWh/yr | 7.5584 GWh/yr | 0.2229 GWh/yr (oracle) | saving ratio 1.036 (target 1.0 +/- 0.15) | yes |
| siemens | 42.5 h | 169.0 h | 222.5 h | 53.5 h (oracle) | degrading assets detected 1.0 (target 1.0 +/- 0.05) | yes |
| grieg | 194.68 t | 180.90 t | 180.90 t | 13.78 t saved (baseline) | schedule feasible 1.0 (target 1.0) | yes |
| grieg_offshore | 19.47 t/voyage | 14.40 t/voyage | 13.74 t/voyage | 0.66 t/voyage (oracle) | saving holdout ratio 1.14 (target 1.0 +/- 0.35) | yes |

## One result to watch

On this synthetic winter week, the `glitre` model has higher realised cost
(185,559 NOK) than the naive rung (182,831 NOK), even though its MAPE is lower in
the main demo. Decision regret, not forecast error, is the number that matters.
Keep this visible and investigate with real winter load. Do not hide it behind a
better-looking metric.
