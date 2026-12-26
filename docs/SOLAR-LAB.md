# Annual PV and storage lab · untested

The annual screening engine is independent of the short-window LP. Invoke
`nbd.engines.solar_lab.run(params)` with the named controls from FIELDS.
The effective inputs are returned under parameters. Omitting csv selects a seeded
synthetic year. Preserve original data privately alongside source_digest for replay.

🔴 MANUAL: obtain customer approval for server upload, retention and access.
The output includes hourly site data. Use synthetic data until this is resolved.
Provide csv as comma-separated UTF-8 text with time (ISO 8601 including UTC offset)
and load_kw (gross demand). Every hour of the selected Europe/Oslo year must occur
once including both autumn offsets. Optional aligned inputs are spot (NOK/kWh),
temp_c, wind_ms, snow_fraction (0–1) and poa_wm2 (plane of array).
Absent fields use scenario assumptions. Supplied POA fixes orientation, so replace it
when changing tilt or azimuth. CSV values remain unverified.

🔴 MANUAL: confirm roof geometry, weather, module loss and temperature curves,
inverter characteristics, battery warranty, costs and actual tariff. Defaults are
assumptions. Angles use degrees clockwise from north for azimuth. Rates use fractions.
Hourly DC yield uses an approximate solar projection and weather response.
Packing uses gross usable area and whole modules. No spatial roof or shadow solver.

Dispatch follows PV surplus and load deficit with perturbed requests, limited by
available power, energy, reserve and temperature-dependent losses. No grid charging.
The first hour starts at minimum SOC. No terminal credit. Monthly peak charges
compare against grid-only demand. The engine replays the reference year hourly over the project life. It resets usable storage to empty each January and applies load growth, generation shocks, degradation and battery ageing. Cell replacement occurs at year end. LCOS includes foregone
exports. Payback requires sustained discounted recovery. IRR is omitted when
ambiguous or outside the search bracket. Percentiles vary spot prices, demand tariffs and cell cost across 200 draws conditional on one seeded physical trajectory.
The design grid samples requested and reduced capacities. It cannot certify optimality.

Later validation should cover leap years, DST folds, duplicates, zero generation,
inverter clipping, AC and SOC balances, replacement timing and an independently
priced bill. Compare synthetic and authorized metered years. Chart views use
elapsed hours. Additional views include an annual transfer Sankey, sensitivity tornado, sampled design table and rotatable roof with conceptual OBJ export. These are research diagrams. Site survey, mounting details and spatial irradiance remain outside the model.
Optional CSV fields include pv_observed_kw, import_fee (NOK/kWh) and peak_NOK_kW (constant within each month). Use the monthly bill breakdown and observed PV errors to check the model against a tariff and meter. This is a self-consumption heuristic with an assumed annual reset.
