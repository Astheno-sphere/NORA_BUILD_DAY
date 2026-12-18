# Scientific benchmark boundaries

These are seeded synthetic method checks, not company evidence. Gate success
does not authorise real feeder dispatch or winter road treatment.

## Glitre day-ahead calibration

- Train the fixed gradient-boosted load model on the first 35 days of a
  42-day synthetic winter. Reserve the final 168 hours for evaluation.
- Estimate the placeholder feeder limit from the training prefix only.
  Calibration residuals come from phase-matched final weeks of four prior,
  separately seeded synthetic winter trajectories (2021–2024).
- At the start of each 24-hour block, both target lags (24 and 168 hours)
  are observable. Plan and execute only that block, carrying state of
  charge into the next one. Synthetic realised temperatures and prices
  are treated as perfectly known day-ahead covariates.
- Evaluate the held-out week against the nominal 90% residual band. The
  reported coverage is empirical: hourly errors are serially dependent and
  synthetic. The usual exchangeability-based conformal guarantee does not
  apply to an actual feeder. Report interval width as well as coverage.
- Perfect full-week foresight is an oracle lower-cost bound, not a
  deployable policy. The existing calibration tolerance and regret gate are
  unchanged.

Regression coverage: changing all holdout load outcomes must not change the
training-derived limit, prior-winter residuals, or predictions for the first
holdout day. It must not change the same-hour-last-week baseline.

## Winter route comparison

A route's distance is recomputed on the original floating-point matrix.
Every synthetic service node must appear exactly once, routes must match the
fleet count, each round trip must stay within its shift cap, and supplied
unserved-node metadata must agree with the actual assignment. A missing,
duplicate, out-of-range or invalid node blocks the comparison. A failed
candidate is not exported as a truck assignment. Priority-phase solutions are
also audited independently; the model is per-truck A-first, not a guaranteed
fleet-wide A-before-all-other-roads policy.

Two distinct 35-segment, five-truck synthetic benchmarks share the workload,
seed and illustrative geometry but differ in shift constraint:

| Scenario | Shift | Purpose |
|---|---:|---|
| Original adverse fixture | 260 km | One fixed-district route exceeds the limit. Keep the result explicitly abstained, with null chosen distance and baseline gap. |
| Separate feasible benchmark | 340 km | Audited equivalent-service route comparison. The prior calibration and distance-gap thresholds remain unchanged. |

The 340 km scenario is not a corrected result for the original 260 km
constraint. The original fixture remains embedded in the backtest report
and must abstain. The gate fails if it unexpectedly does not. The benchmark's
legacy baseline-gap metric represents avoidable distance relative to the
sector plan, not optimality regret. The heuristic solver is not a proven
oracle. Solver time limits may yield different feasible distances on another
machine.

The operational demo defaults to 45 segments with a 260 km shift; it is a
different workload. If any compared plan is infeasible, its savings and
clearance metrics are not reported. Feasible modelled distances are still
not measured road savings. Real network, winter service rules, contractor
logs and independently reviewed operational evidence are necessary before
field use.

Run:

```bash
NBD_OFFLINE=1 python -m evals.backtest
NBD_OFFLINE=1 pytest -q tests/test_backtest.py tests/test_glitre_backtest_science.py tests/test_winter_route_audit.py
```
