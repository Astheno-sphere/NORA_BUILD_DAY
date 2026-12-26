# Pilot inputs and private workers

Use [Winter](WINTER-LAB.md), [Solar](SOLAR-LAB.md) and [Safety and installation](SAFETY-INSTALL.md) to prepare study inputs. The default server still processes studies synchronously. No runtime database is required in that mode.

## Local worker pool

🔴 MANUAL: Use a private directory and supply NBD_STUDY_DB as an absolute SQLite path. Set NBD_STUDY_USERS on the web process to a JSON array with tenant, name, role and token fields. Use separate random secrets of at least 32 characters. Set NBD_TOKEN separately for the existing server. Never commit these values.

1. Start `python -m nbd.jobs` with the database path, from the same revision as the server. Start additional processes for local parallelism. Keep SQLite on local disk.
2. Start `nbd serve`. In /workspaces open Private worker queue and enter the study token. Enter the server token under Access if configured.
3. Submit a study. Keep its job ID to fetch the packet later. Polling stops after about twenty minutes. A worker can reclaim a lease after thirty minutes and makes at most two attempts. Do not queue irreversible operations.
4. POST JSON to /api/jobs/submit, status, cancel, download, metrics or audit with X-Study-Token and the configured X-NBD-Token. Submit accepts model, params and optional parent. Status, cancel and download take an id. Other actions take an empty object.
5. `python -m nbd.jobs --expire-days 30` clears completed packets older than thirty days. It keeps event metadata. Protect backups separately.

Readers can inspect and download tenant packets. Analysts also submit and cancel their own waiting jobs. Admins see the tenant audit trail and can cancel pending work within the tenant. The queue limits outstanding or recent jobs per tenant. Only the job API has this scope. Existing local workflow endpoints remain shared. No public hosting, SSO, encrypted store, cluster coordination or cross-tenant assurance is implied.

## MCP

Use probe_source for one named provider, validate_dataset for connector input rows and decision_card for an accepted run. elicit_decision lists required fields. open_pilot previews the choice, owner, review date, baseline, metric, unit and source. Only explicit confirm=true writes the review. Read nbd://ledger/summary and nbd://reports/{run_id} through the local gateway.
