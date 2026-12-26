# Phase two · deferred verification

Everything added in this programme is untested. Start from a clean checkout of the PR revision. Retain git rev-parse HEAD, Python version, OS and resolved packages with the research record. Use a private directory outside the checkout for exports. No credentials or customer files in fixtures.

## 1. Verify installation before numerical results

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pip check
python -m compileall -q src/nbd
export NBD_OFFLINE=1
python -m pytest tests/test_fusen_window.py tests/test_winter_budget.py tests/test_install_flow_and_safety.py
python -m pytest tests/test_industrial_workspaces.py -k 'not leap_year'
python -m pytest tests/test_industrial_workspaces.py -k leap_year
python -m pytest
```

Expected behaviour is a clean dependency check, no compile errors, explicit rejection of incomplete years, no unintended network calls and no released result after a failed screen. The leap-year check is deliberately last among targeted tests. Investigate failures before raising any score. Check pre-existing tests and documentation for stale annual KPI assumptions.

## 2. Check preserved workflows

```bash
nbd workflow fusen
nbd workflow fusen_install
nbd workflow vegvesen_winter
nbd workflow vegvesen
nbd serve
```

Inspect the decision contract, gate results, provenance, actual CSV, report, workflow packet and refusal paths. Inspect /labs and /workspaces on localhost port 3000. Withhold a result when the workflow refuses. Check keyboard interaction, narrow and desktop layouts, token failures, no WebGL, disabled optional providers and stale charts after failed input changes. Check console errors and network payloads. Record run IDs and screenshots. No software release until this succeeds.

## 3. Demonstration order

1. Battery evidence first. Check repeated and missing timestamps, Oslo spring and autumn changes, 8,760 and 8,784 hour years, negative prices, export conventions and a known monthly bill. Compare the requested design and grid-only case. Ensure no short-window annualisation. Confirm synthetic columns remain visible.
2. Winter. First use the small synthetic network. Compare fixed, preventive, forecast and robust scenarios with identical weather. Freeze inputs before introducing a truck failure. Check return paths, forbidden turns, inventory, reload time, shift hours, runoff balance, forecast bands and unserved edges. Only then prepare the local graph with nbd osm slice in an authorised connected session, and separately inspect MET timestamps and the assumed depot.
3. Safety. Use 20 then 60 MNOK with the same inventory and priors. Independently sum funded cost, check one treatment per segment, last-year isolation, zero-crash segments, severity subsets and solver gap. Compare the held-out predictions and residual map against a naive rate. Repeat in a second geography.
4. Installation. Check a one-crew, one-panel deterministic case before increasing crews. Verify non-overlapping crane intervals, weather stops, duplicated material, fixed seeds and paired draw identities. Compare team movement against a measured path. Do not use for individual performance decisions.

## 4. Replay and feedback

Download an original **private run** from /workspaces. Legacy /labs exports have a different schema. Replace filenames below with private paths.

```bash
python -m nbd.science.experiments run.json
python -m nbd.science.experiments run.json --replay
python -m nbd.science.registry studies.sqlite run.json
python -m nbd.science.registry studies.sqlite --review RUN_ID 'Investigate held-out residuals'
```

Expect input, output and source checks to pass for an unchanged packet. The replay option recomputes the output and checks exact equality. A time-limited MILP, changed numerical library or dependency drift can break exact replay. Preserve both outputs and explain the discrepancy. Review status is independent of the hashes. Record a hypothesis in the review ledger, change one parameter and save the child run. A duplicate registry ID should be rejected.

## 5. Release decision

Repeat with optional adapters in separate environments. Confirm version pins, independent objective and unit matches, performance limits, access controls, failed service behaviour and input retention. Obtain domain-owner approval of thresholds, holdout design, tolerance, claim wording and permitted use. A model capable of drawing a map is still a research model. Publish only evidence backed by the corresponding run and field protocol.
