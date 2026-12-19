# Manual to cited rules

Engine: `src/nbd/engines/manual_rules.py`. Company agnostic. First target: a long road-operations
manual (Statens vegvesen salting). The real manual is not in this repo and is not invented.

Pipeline: ingest (pages, hashed chunks) -> extract (temperature condition + material + dose) ->
citation gate -> apply (cited action or abstain) -> learn (outcomes update a Beta posterior per rule).

Gate: a rule is kept only if it carries doc, page and chunk hash, the hash matches the cited page, and its
quote is a verbatim substring of that page. Otherwise it lands in `refused` with the reason. Prohibitions
("dry salt is not used below -8 C") block that material. No matching rule, or only prohibitions: abstain.

Use:
```
nbd manual                       # extract from the built-in SYNTHETIC fixture
nbd manual --temp -5 --surface snow
nbd manual --path manual.pdf     # needs: pip install 'nbd[docs]'
```
MCP: `manual_extract_rules`, `manual_apply_rules`, `manual_record_outcome`.

Scope: extraction and lookup only. Pattern extraction handles English and a few Norwegian cues and will miss
tables and figures; every rule needs human review against the source before any operational use. The fixture
numbers are invented and labelled `synthetic fixture` in every output.

Observability: `src/nbd/core/telemetry.py` writes spans and counters (workflow solve and surface time,
HTTP live/cache/none per host) to `.cache/telemetry/`. `nbd obs` and MCP `telemetry_summary` show p50/p95.

Plug and play: `docker compose up console` (console on :3000), `docker compose --profile test run rehearsal`,
or open the repo in a devcontainer.
