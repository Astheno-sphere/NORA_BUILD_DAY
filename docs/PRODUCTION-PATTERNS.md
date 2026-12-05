# Production patterns — what we adopted, what we parked (2026-12-06)

Sources (both MIT, read 2026-12-06):
- DevelopersGlobal/ai-agent-skills — 38 SKILL.md agent operating skills.
- FareedKhan-dev/production-grade-agentic-system — 7-layer agentic stack
  (LangChain/LangGraph, FastAPI, Postgres, Langfuse evals, Prometheus/Grafana).

## Adopted into NORA_BUILD_DAY
| Pattern | Source | Where it lives now |
|---|---|---|
| Circuit breaker on live calls | prod-agentic service layer | src/nbd/core/circuit.py, wired into get_json |
| Deterministic evals grader | prod-agentic evals/ (LLM-as-judge) | evals/grade.py — deterministic, no LLM, CI-safe |
| Schema-first output validation | DG ai-output-validation | already Result/report gates; Pandera at L1 next |
| Agent operating skills | DG skills (17 of 38) | skills/ (MIT, attribution in skills/ATTRIBUTION.md) |
| Settings from environment | prod-agentic config | already src/nbd/config.py |
| Sanitisation at boundaries | prod-agentic utils | already: secrets never in repo; capture sheets typed |

## Parked, with reason
| Pattern | Why parked |
|---|---|
| LangChain/LangGraph agent graph | Our "agent" is the Decision Card compiler; solvers write numbers, not an LLM loop. Wrong weight for a venue laptop. |
| Langfuse traces + LLM-as-judge | Non-deterministic grading cannot gate numbers; our grader is deterministic. |
| Prometheus/Grafana | Observability need is a run ledger + prefetch table (release asset), not a metrics stack. |
| FastAPI gateway + auth | CLI/MCP is the interface; no server at the table. |
| Postgres persistence | Cache tarball + report.json is the persistence contract. |
| Docker compose stack | Single venv + offline cache is the deployment. |

Rule: a pattern is adopted only if it strengthens a gate, a test, or the
offline path. Everything else stays in the catalog as candidate/watch.
