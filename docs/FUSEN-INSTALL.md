# FUSen installation waste, movement and research pack

Date: 2026-12-16. Status: method demo with synthetic inputs. Not FUSen company evidence.

This is a new FUSen decision, separate from battery sizing. It asks which
measures cut installation waste and handling load without shifting risk to
workers. It covers all three measurement tiers: process time study, task-level
movement coding and sensor validation.

## 1. What the workflow does

`nbd workflow fusen_install` runs `src/nbd/solutions/fusen_install.py` through
the same G0-G6 runner as the other workflows.

- **Baseline:** seeded synthetic sites, waste streams with kg, NOK, stream and
  cause, and a task-level movement sample.
- **Simulate:** measure waste, motion waste share, handling dose, double-coding
  reliability and a simulated sensor travel check.
- **Optimise:** a HiGHS knapsack picks measures under a budget. A team
  gain-share pays only when portfolio rework falls to the quality guardrail.

The model is hypothesis-generating. Effect sizes, costs and sensor errors are
scenario assumptions until a pilot replaces them with measured values.

## 2. Parameters to include

Measure at task, crew-day and site level. Keep the stage label: pre-assembly or
site installation.

| Group | Parameters | Unit / instrument |
|---|---|---|
| Context | Roof type, slope, height, access, module count, kWp, mounting system, BOM, weather, crew size, experience, staging distance | Work order, site survey, weather log |
| Work flow | Task steps, cycle time, takt time, trips to store or truck, waiting, rework, schedule variance | Time study, video, work order |
| Waste | Module breakage, rail/cable/foil offcuts, packaging, fasteners, sealant, ballast, leftover stock, return trips, rework hours | Scale, photos, BOM, waste log |
| Waste cause | Design, cutting, damage, ordering, handling, weather, quality | Short cause code per waste event |
| Quality | First-time-right, inspection pass, torque checks, IEC 62446-1 commissioning checklist, callbacks, punch list | Inspection record |
| Safety | Near misses, incidents, heavy lifts, awkward postures | Safety log, REBA/RULA sample |
| Worker | Skills matrix, tenure, team familiarity, training, fatigue, autonomy, voice, fairness perception | Survey, roster, interview |
| Incentive | Type, formula, cap, payout period, team or individual, quality and safety gates, appeal path | Scheme document, survey |
| Knowledge | Pre-task brief, post-task debrief, defect and near-miss log, suggestions adopted, standard work adherence | Logs, interviews, observation |

Report waste in kg, metres, units and NOK, and per kWp and per crew-day.

## 3. Three measurement tiers

### Tier 1: process time study

Observe each task step for 15 to 20 cycles per task across at least 2 crews and
2 sites. Record start and end time, step, crew, site, roof type, weather, tool,
waiting, rework and waste events. Weigh waste on a calibrated scale and link it
to the BOM.

### Tier 2: task-level movement coding

Code the 3 to 5 tasks with the most waste or variation. The engine codebook is
in `src/nbd/engines/motion.py`.

| Code | Category | Meaning |
|---|---|---|
| `assemble` | value-added | Join or fasten parts that stay in the installation |
| `position` | necessary | Align a part before fastening |
| `inspect` | necessary | Check a joint, torque, label or value |
| `reach` | waste | Move an empty hand to an object |
| `grasp` | waste | Close the hand on an object or tool |
| `move` | waste | Carry an object or tool between two points |
| `release` | waste | Open the hand to let go |
| `hold` | waste | Support an object without moving it |
| `search` | waste | Look for a tool, part or instruction |
| `wait` | waste | Idle while another worker, lift or permit is not ready |
| `rest` | waste | Recovery pause |

Record per movement: `cycle_id`, `seq`, task, rater, code, duration in seconds,
load in kg, posture score (1 neutral to 4 severe) and hand travel in metres.
Use two coders on 15 to 20 % of the sample. Target kappa of 0.80 or more for
codes and ICC of 0.90 or more for durations. If agreement is lower, refine the
definitions and retrain.

### Tier 3: sensor validation

Use fixed or egocentric cameras with pose estimation, or IMU gloves, only after
tier 2 shows value. Treat pose models as a measurement aid, not truth. Compare
per-cycle hand travel or reach counts against human coding. Report bias, MAE,
RMSE, relative MAE and correlation. The workflow shows this check on synthetic
values.

## 4. Metrics

- **Waste intensity:** kg waste per kWp installed, and NOK per kWp.
- **Effective installation rate:** kWp installed and accepted first time /
  total crew-hours, including rework.
- **First-time-right rate:** passed first inspection / total inspections.
- **Motion waste share:** waste-code time / total coded time.
- **Handling dose per panel:** sum of load kg x posture factor, per panel.
  Posture factors are 1.0 neutral, 1.5 moderate, 2.5 awkward and 3.0 severe.
- **Hand travel per panel:** hand travel metres / panels.
- **Knowledge use:** suggestions adopted, standard-work adherence, days to
  competence for a new installer.

Use a small scorecard. Do not pay on the motion metric alone. Pair productivity
with quality and safety guardrails.

## 5. Research-grade protocol

### Phase 0: co-design and protocol

Run a workshop with installers, supervisors and the safety representative.
Agree the definitions of waste and task steps. Write a protocol with one primary
outcome, for example waste kg per kWp. Pre-register it on OSF. Keep an audit
trail of changes.

### Phase 1: baseline and measurement quality

Measure 2 to 4 weeks across 2 to 3 crews and sites. Weigh waste, photograph it
and check BOM records. Run a repeatability check for timing and weighing. Record
how filming changes behaviour by comparing first days with later days. Use
calibrated scales and a standard clock or tablet.

### Phase 2: design

Use a multiple-baseline design across crews and sites when there are few crews.
If FUSen has enough crews or sites, use a stepped-wedge or cluster design. You
can also run paired A/B tests on the same task with random order. Control for
roof type, weather, crew experience and learning. Add a wash-in period.

### Phase 3: analysis

Use mixed-effects models with random effects for site and crew. Pre-specify the
primary outcome. Report effect sizes with 95 % confidence intervals, not only
p-values. Use the pilot to estimate variance and power the main study. Plan for
missing data and run a sensitivity analysis without the first video-reactive
days.

### Bias controls

Watch for the Hawthorne effect (filming changes behaviour), selection of best
crews, seasonality, learning curves, attrition and measurement reactivity. Code
video blind where possible. Keep an intention-to-treat analysis. Do not drop
unfavourable sites without a stated reason.

## 6. Worker knowledge and incentives

Workers hold the tacit knowledge about what wastes time and material. Capture it
with:

- co-design workshops and critical incident interviews;
- think-aloud on a few tasks;
- post-task debriefs and a suggestion log with a response for each entry;
- a skills matrix and standard work sheets updated from accepted suggestions;
- a knowledge-use measure: suggestions adopted, adherence and time to competence.

Test incentive schemes as an intervention. Do not assume a bonus changes
behaviour. Compare team gain-sharing with a quality and safety gate against
current practice. If FUSen asks for piece rate, compare it in the same design.
Measure waste, quality, safety, fairness, effort-reward balance and gaming, such
as hidden defects or under-reported waste.

The workflow's gain-share pays only when portfolio rework is at or below the
guardrail and at least one measure is active. It is a payout rule, not a causal
claim. The pilot must estimate the behaviour effect.

## 7. Ethics and data protection

- Get informed consent for observation, video and surveys.
- Notify Sikt and do a data protection impact assessment for video or wearables.
- Minimise data and set a retention period.
- Report at team level. Do not use research data for discipline or pay without
  a separate agreement.
- Involve the union or verneombud. Pay workers for extra participation time.
- Let workers validate the taxonomy and findings before scaling.

## 8. Outputs and research-grade checklist

Produce a protocol, data dictionary, coding manual, consent forms, reliability
report, de-identified dataset, analysis script, case study and limitations.
Sign off a one-page report with FUSen before scaling.

Research-grade means: a stated decision and primary outcome, pre-registration,
validated instruments, reported reliability, a controlled or multiple-baseline
design, effect sizes with intervals, bias checks, ethics approval or
notification, worker co-design and a reproducible analysis pipeline.

## 9. Code map

| File | Role |
|---|---|
| `src/nbd/engines/motion.py` | Movement codebook, metrics, kappa/ICC reliability, sensor agreement |
| `src/nbd/connectors/synthetic.py` | Synthetic sites, waste streams, motion ratings |
| `src/nbd/solutions/fusen_install.py` | Gated workflow: baseline, simulate, optimise, gain-share |
| `problems/fusen-install-01.yaml` | Decision contract and primary KPIs |
| `tests/test_fusen_install.py` | Metric, reliability, guardrail and workflow tests |
