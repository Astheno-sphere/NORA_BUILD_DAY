# Winter maintenance: descriptive baseline and pilot evidence gate

NORA's winter-maintenance research target is to compare operating costs **only**
where the applicable approved maintenance requirements and service outcomes are
maintained. Equal weather inputs, arithmetic doses, assumed floors or modelled
costs do not demonstrate equivalent road friction, verified compliance or savings.

## Interfaces

- `nbd.solutions.salting_baseline.historical_baseline(events, source_ref=...)`:
  accepts source-supplied observed costs, requires unique event IDs and validates
  positive lane-km and finite, nonnegative traffic and cost. Returns grouped counts,
  median and P90 cost per lane-km, exposure-weighted rates and thin-cell flags.
  The source reference identifies the original contract-ledger snapshot; it is
  not an automated authentication or approval. No counterfactual is inferred.
- `nbd.solutions.salting_baseline.before_after(synthetic_ledger(), SaltingParams())`:
  retained as a reproducible arithmetic fixture only. It rejects unmarked ledgers.
  Hypothetical cost differences are explicitly labelled; saving estimates are
  null, status is `abstain`, and operational use is prohibited.
- `nbd.solutions.winter_evidence.evaluate_paired_study(pairs, evidence)`:
  screens independently reviewed, measured reference and candidate outcomes.
  It never produces a road-treatment plan, permits deployment or validates
  official requirements. The strongest possible result is `review_candidate`.

Run the offline fixture and tests:

```bash
python -m nbd.solutions.salting_baseline
python -m pytest tests/test_salting_baseline.py tests/test_winter_evidence.py
```

## Historical ledger contract

Required columns: `event_id`, `road_class`, `aadt`, `cost_nok`, `lane_km`.
Define cost scope consistently, retain the event's audited inputs, and do not
interpret descriptive costs as unnecessary expenditure. No real ledger has been
supplied to this implementation.

## Paired pilot evidence

The evaluator accepts **distinct observed interventions** paired prospectively
under a reviewed randomized matched-block study protocol, never predictions
for the same road event. Each row must contain:

- unique pair ID and globally disjoint reference/candidate observation IDs;
- an independently defined dependence block and pairing evidence reference;
- applicable approved rule version;
- equal measured lane-km exposure and observed costs from the same cost scope;
- measured friction on the same calibrated measurement basis, with documented
  strictly positive absolute measurement uncertainty bounds for both arms;
- explicit booleans recording whether approved service criteria were met for
  both arms.

`StudyEvidence` holds caller-supplied references to source, protocol, rules,
approval, pairing review, independent block review, measurement and cost records.
These references require actual independent review. The canonical field digest
from `paired_ledger_sha256` binds the evaluator to validated scientific fields
and is row-order independent; hashing does not authenticate the source.

The screen requires at least 20 independent blocks as a minimum data gate,
not a sample-size or power guarantee. It checks every observed service outcome,
subtracts both friction uncertainty bounds from each measured difference, and
withholds a positive screen when deterioration cannot be excluded. It then
computes equally weighted block means and one-sided t bounds (97.5% each for
two endpoints, nominal joint 95%) for conservative friction difference and
observed cost difference per lane-km. The assumptions of independence,
measurement uncertainty and suitable distributions must be reviewed externally.
A positive mean alone is insufficient. The output is not an estimate of total
contract savings, a causal finding, a future safety guarantee or an instruction
to change treatment.

## Before real use

1. Obtain authorised historical contract-area data and approved governing clauses,
   local exceptions and effective versions from the responsible authority.
2. Use descriptive baseline with transparent input provenance and missingness
   review; do not fill missing friction or compliance outcomes with guesses.
3. Calibrate and independently validate a physical road-weather model (RoadSurf
   is a candidate, not integrated or tested in this implementation).
4. Design and approve prospective independent pilot evidence before running
   the screening evaluator. Confirm statistical design, service requirements,
   sensor calibration, uncertainty and cost boundaries.
5. Operate in retrospective/shadow research mode. A separate qualified human
   review and real operational approvals are required; this module cannot
   control salt spreaders or authorise field interventions.
