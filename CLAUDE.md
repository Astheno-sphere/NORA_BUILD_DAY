# NORA_BUILD_DAY: instructions for Claude

Other agents (Nordlys, Qwen, Codex): read AGENTS.md. Same rules.

## Start of every session
1. Read `STATE.md`. Continue from "Next", not from scratch.
2. `pip install -e ".[all]"` then `pytest -q` and `NBD_OFFLINE=1 nbd demo all`. Fix red before building.
3. End of session: update `STATE.md` (done, not verified, next). Interrupted work must be resumable from it.

## Architecture (see ARCHITECTURE.md)
`connectors -> engines -> solutions -> cli / mcp_server`. A layer only imports layers below it.
- New company problem = new `solutions/<name>.py` with `run(**params) -> Result`, registered in
  `solutions/__init__.py` (SOLUTIONS and COMPANY_OF). CLI and MCP pick it up automatically.
- Reuse an engine before writing one. Engines are company-agnostic.
- Every Result states three layers (baseline, predict or simulate, optimise), KPIs before vs after,
  `data_source`, assumptions and a pilot line.

## Data
- Every connector falls back live -> `.cache/` -> synthetic and reports which. Never present synthetic
  numbers as a company's numbers.
- The Claude workspace cannot reach the Norwegian APIs. Live data arrives via the `fetch-data`
  workflow (release `data-latest`) and `nbd pull-data`. Do not retry blocked hosts with other tools.
- New external source: add it to `connectors/live.py`, `connectors/__init__.py` REGISTRY and a probe in
  `connectors/probes.py`.
- Company facts in `src/nbd/data/companies.yaml` need a source URL. Guesses go under `hypotheses`.
- No company logos or trademarks in the repo. `companies_registry.json` is machine-written only.

## Borrowed code
`src/nbd/vendor/offsim/` is copied from Astheno-sphere/offshore_simulations (pinned SHA in its
`__init__.py`). Do not edit there; change upstream and run `tools/sync_offsim.sh`.

## Git
- Commits are authored as Arshad Akhtar Abbasia <arshad.a.abbasia@himolde.no> with Claude as
  co-author trailer. Only pure coding commits may be authored by Claude.
- Work on a branch (`build/*`, `claude/*`), open a PR to `main`, CI must be green.
- Secrets live in GitHub secrets / variables only, never in chat or files.

## Style
Compressed and direct. No em dashes. Visual output: oxblood #6B1E2E, gold #C9A227, charcoal #24242A,
paper #F6F1E7, Montserrat.
