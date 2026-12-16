# FUSen efficiency — worker efficiency + wastage reduction

Table direction (16 Dec 2026): FUSen lane is efficiency — worker efficiency and
reduction of wastage in installation — alongside the battery-sizing workflow.

Code: `src/nbd/solutions/fusen_efficiency.py` · Run: `python -m nbd.solutions.fusen_efficiency`

## Baseline
Crew-hours per kWp by roof type x size band, median + P90, thin cells labelled.
Wastage ledger per job: material offcuts (kg), rework visits, idle hours,
travel km. Cost = crew + waste + rework + travel + idle, all params named.

## Heuristics
Kit completeness check before dispatch (rework -60%), rail/cable cut-plan
(waste -35%), route clustering (travel -20%), weather-gated dispatch with
Frost/yr.no (idle -50%), crew-hours pulled toward norm, never below it.
Cut percentages are heuristic assumptions to calibrate on FUSen job history.

## Before / after demo (300 synthetic jobs, labelled)
Cost 18,793,866 -> 16,785,081 NOK (-10.7% of demo); crew-hours 23,559 -> 22,701;
waste 42,741 -> 27,781 kg; rework 155 -> 62 visits; idle 960 -> 480 h.
Mechanism proven, saving not yet: real number needs FUSen job ledger
(hours, material ordered vs installed, rework reasons) for one quarter.

## Pilot
48 h: baseline cells + wastage Pareto from their job sample.
6 weeks: kit-check + cut-plan + clustered scheduling on live jobs, scorecard
hours/kWp, waste kg/kWp, rework rate — saving at equal quality sign-off.
