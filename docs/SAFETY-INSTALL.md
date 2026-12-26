# Safety and installation labs · untested

Keep the existing workflows as fallbacks. These experimental modules use NumPy and SciPy, accept dictionaries through run(params) and export audit metadata.

## Road safety

🔴 MANUAL: Supply a JSON array of unique road segments with id, projected x and y in common units, km, aadt, speed in km/h, cost in MNOK and aligned annual integer arrays crashes and serious (serious subset, oldest first, at least three complete years). Include zero-crash segments. Verify geometry, coverage and stable exposure externally. No automated NVDB inventory join. Supply measures as arrays of name, beta alpha, beta beta and positive cost multiplier through the API. Review suitability by site before real use.

Try budget 20 then 60 on identical inputs. Check feasibility, allocation changes and last-year MAE. Annual risk intervals condition on fitted NB2 coefficients and gamma random effects. Predictive intervals add Poisson noise. Severity weights and shared beta treatment assumptions drive weighted benefits. No causal estimate, treatment harm, coefficient uncertainty, spatial correction or formal confidence bands. Moran I uses three nearest neighbours. The projected scatter lacks a basemap and uses local coordinates. A supplemental chart splits serious and other counts.

## Installation

🔴 MANUAL: Calibrate team-level time, crane and weather inputs, defect frequencies and roof access with consent. Never upload worker identifiers. The UI exposes all defaults. Rows assume two metres pitch and columns one metre. One crane trip per panel. Each defect consumes one extra panel and one assembly cycle. A common stoppage and matched random draws pair scenarios. Verify queue ordering, material balance and repeated-seed reproducibility before interpretation.

Only loaded travel is minimised over edge staging points. The schedule is greedy. The trial chart uses descriptive population SD, not calibrated process limits. The roof is an axonometric schematic with paths. Supplemental views show a rotating conceptual panel array, sampled walking distance per cell, activity totals and material split. Crane collision planning, measured paths, site constraints and ergonomic validation remain open.


Supply annual_aadt arrays matching the crash years, a region and eligible treatment names per segment. An empty eligibility list excludes a segment. Use held-out regional calibration diagnostics before comparing portfolios. Installation supports blocked_stages, reach_m and aggregate observations containing install_min, crane_min, panels and defects. Never supply staff identifiers.
