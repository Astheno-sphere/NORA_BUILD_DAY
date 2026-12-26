# Manual Intervention Register

Use synthetic mode until the data owner approves the relevant step. Credentials belong in a local environment or secret manager. Do not commit keys or customer exports.

|Owner and requirement|Reason and connection|
|---|---|
|🔴 MANUAL: Research lead approves baseline, study period, acceptable errors, held-out sites and operating thresholds.|Freeze in the study protocol before scoring. Current settings are illustrative.|
|🔴 MANUAL: Vegvesen supplies certified depots, directed service inventory, turn pairs, bridge and tunnel restrictions, widths and protected zones.|Enter network in winter_lab.run. Local OSM samples cannot certify restrictions. Attribute OpenStreetMap and review ODbL before redistribution.|
|🔴 MANUAL: Maintenance team provides calibrated road temperatures, friction, precipitation, radiation, traffic, residual salt and runoff.|Use hourly weather rows, revise surface parameters and compare with field sensors. MET does not supply all fields in this adapter.|
|🔴 MANUAL: Fleet manager supplies vehicle type, rates, plough, inventory, shifts, reload observations, failures and authorised practice.|Use vehicles and winter overrides. Replace the four-hour reference with observed practice before claiming savings.|
|🔴 MANUAL: Safety analyst supplies full NVDB inventory including zero-crash roads, aligned exposure and history, severity rules, costs and treatment evidence.|Use safety inventory JSON and priors. Confirm eligibility and effect uncertainty by measure. The capped connector is insufficient.|
|🔴 MANUAL: FUSen and customer authorise meter use, storage, retention and server location.|Use localhost, annual offset-aware CSV and private storage. Exports include submitted files. Exclude personal identifiers.|
|🔴 MANUAL: Electrical engineer supplies roof survey, obstructions, POA or weather data, efficiency curves, tariff sheets, interval bills, warranties, replacement and discount assumptions.|Use solar inputs and separately compare invoices. Never infer a bankable return from a demo.|
|🔴 MANUAL: Installation pilot owner approves crew aggregation and supplies time studies, staging, lift records, waste tickets, defects, weather and site constraints.|Set install defaults and validate against held-out roof teams. No individual monitoring or automatic bonuses.|
|🔴 MANUAL: Operator configures NBD_TOKEN for a protected server and ensures authenticated hosting, encryption and restricted artifact access.|The built-in server is intended for local research. POST token checks do not secure all GET endpoints.|
|🔴 MANUAL: Data engineer prepares nbd osm slice or supplies audited network JSON. Confirm provider terms and identifying user agent before online access.|Existing MET, PVGIS, NVDB and spot connectors require source availability. The four workspaces can start without online sources.|
|🔴 MANUAL: Platform owner provisions services and approves destinations.|NBD_POSTGIS_DSN, NBD_VALHALLA, MLflow tracking and OpenTelemetry exporters are optional. Avoid uploading private inputs.|
|🔴 MANUAL: CAD owner confirms units, rights, licensed Rhino Compute, approved Grasshopper definition and IFC roof IDs.|Configure NBD_RHINO_COMPUTE and NBD_COMPUTE_KEY if needed. Local OBJ is the portable default.|
|🔴 MANUAL: Release owner pins compatible dependencies, reviews third-party terms, archives exact revisions and signs off field validation.|See OPTIONAL.md and RUNBOOK.md. Research status cannot be lifted by UI checks.|
