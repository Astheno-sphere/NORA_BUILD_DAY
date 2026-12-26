# Engineering labs · draft

The goal is to reproduce a decision from raw observations, explain what changed relative to the baseline, and identify which missing measurement could reverse it. All results remain research scenarios. No operational dispatch, investment recommendation or payroll approval is implied.

## Running the draft

Start `NBD_OFFLINE=1 nbd serve` from an installed checkout, then open [Engineering labs](http://127.0.0.1:3000/labs). Offline mode is useful for studying controlled scenarios. To exercise configured connectors, omit the offline flag and inspect the source labels on each result. Enter the server token only when configured.

| Workspace | First experiment | Decision evidence |
|---|---|---|
| [Fleet](http://127.0.0.1:3000/labs#vegvesen_winter) | Halve hopper capacity with the same seed | Compare deficit and shift timeline. A distance-feasible route may exhaust material. No refill routing. |
| [Storm](http://127.0.0.1:3000/labs#storm) | Vary initial residue and forecast error separately | Compare salt mass, ice hours and losses. The hourly balance is synthetic and independent of routing. |
| [Safety](http://127.0.0.1:3000/labs#vegvesen) | Enable paired draws and vary effect spread | Compare optimised and blackspot portfolios under identical effect shocks. No statistical confidence claim. |
| [Dispatch](http://127.0.0.1:3000/labs#fusen) | Enable the power grid and vary wear cost | Compare matched hourly series. Wear is charged after the solve. The price floor changes negative spot economics. |
| [Finance](http://127.0.0.1:3000/labs#finance) | Supply full-year benefits and vary replacement year | Inspect discounted flows, payback and sensitivity. No transfer from the shorter dispatch run. |
| [Installation](http://127.0.0.1:3000/labs#fusen_install) | Change lift batch size and rework limit | Separate modelled economic benefit from queue time and hypothetical payout. |
| [Crew replay](http://127.0.0.1:3000/labs#hoist) | Add crews at fixed hoist speed | Inspect waiting, lift occupancy and completion times for a constant-duration workload. |

## How the calculations connect

Four company views call the workflow runner through `POST /api/labs`. The client receives the run record and reads the associated CSV through the handler only after the workflow passes. It compares successive accepted runs in the same browser tab. A run can pass with synthetic data. The workflow gates check internal conditions and do not validate field performance.

Storm and hoist are isolated experiments. Finance executes in the browser. Optional safety and battery analyses use the gated CSV and are outside the signed workflow evidence. Save the experiment JSON separately to retain these outputs. The browser token is excluded.

For a paired sensitivity run, send this body to the lab endpoint.

```json
{"demo":"vegvesen","params":{"budget_mnok":60,"measure_effect":0.3,"effect_spread":0.1,"seed":5},"extended":true}
```

The engine draws a common uniform shock and independent segment shocks. Each segment receives the mean of its two shocks, added to the configured effect and clipped to [0,1]. Both portfolios share each segment's draw. The simulation describes sensitivity to assumed effects. It omits model fitting error and uncertainty about future traffic.

For storage, the optional grid reuses the same load, PV and modelled prices at each point. Each cell solves a new dispatch and reports baseline cost less storage operating cost and wear. A higher saving alone cannot establish the preferred investment.

## Starting assessment

Subjective source review, scored out of ten. These are historical planning estimates. Never raise a score from code volume or the presence of a plot.

|Dimension|Winter|Safety|Battery|Installation|
|---|---:|---:|---:|---:|
|Scientific model|5|5|4|5|
|Data integration|4|5|5|2|
|Optimisation|6|6|6|4|
|Engineering realism|3|3|3|3|
|Visual decision support|3|3|3|3|
|Field validation|2|2|2|2|

## Evidence needed for reassessment

1. Winter · Replay one held-out Molde storm with timestamped station and vehicle traces. Compare sector, shortest-distance and priority schedules using equal coverage. Record missed deadlines, empty hopper events, kg applied and last priority completion. Map straight legs as schematic. Require directed service edges and measured friction before operational use.
2. Safety · Build an inventory including stretches without accidents. Freeze a training period, predict a later period and report calibration by traffic band. Compare portfolios at identical budgets. Separate intervention uncertainty from sampling error.
3. Battery · Align irradiance, prices and meter data by instant. Cross-check the tariff against invoices. Compare perfect foresight against rolling forecasts for a full year, including leap days. Disclose missing intervals and quantify replacement sensitivity.
4. Installation · Compare matched roofs under unchanged quality requirements. Record lift queues, cycle durations and defects. Use blinded double coding for a sample. Report uncertainty by site and crew. Keep worker identity out of telemetry. Require independent sign-off before gain sharing.

## Delivery sequence

P0 covers source alignment, claim labels, salt accounting, parameter controls and inspectable outputs. P1 covers degradation, crew simulation, routing constraints and uncertainty. P2 covers calibrated field replays, parametric roof geometry, BIM and independent replication. The sequence describes intended work. A feature is verified only after a recorded test with its dataset, revision and expected outcome.
