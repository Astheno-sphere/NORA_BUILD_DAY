"""MCP server: lets Claude (Desktop / Code) call the connectors, solvers and gated runs.

Run:  nbd-mcp            (stdio)
Works with the MCP Python SDK 1.x (FastMCP) and 2.x (MCPServer).

Every decision number comes from the gated workflow runner. The run tools return
run_id and provenance. A refused run returns no KPI numbers.
"""

from __future__ import annotations

import json

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

import numpy as np

from . import companies as co
from . import system
from .connectors import REGISTRY, live
from .engines.optimise import battery_dispatch, knapsack_select, speed_plan
from .engines.routing import distance_matrix, solve_cvrp
from .engines.weather import weather_windows as _windows
from .solutions import COMPANY_OF, SOLUTIONS
from .capabilities.mcp_server import register_tools

mcp = _Server(
    "nora-build-day",
    instructions=(
        "Tools for the NORA Problem-Solving Day (16 Dec 2026). Every company has a solve_<company> tool "
        "that returns gated KPIs with a run_id and provenance. Use run_workflow, get_run, list_runs, "
        "compare_runs and explain_kpi to run and cite a decision. Never speak a workflow number without "
        "its run_id. Data tools fall back to cache or synthetic data and say which in 'source'."
    ),
)


def _df(df, src, n: int = 200) -> str:
    return json.dumps({"source": src, "rows": len(df), "head": json.loads(df.head(n).to_json(orient="records", date_format="iso"))})


def _provenance(rec: dict) -> dict:
    return {
        "data_level": rec.get("data_level"),
        "data_source": rec.get("data_source") or "",
        "data_inputs": rec.get("data_inputs") or [],
    }


def _run_view(rec: dict) -> dict:
    """Agent view of a stored run. Refused runs carry no KPI numbers."""
    gated = rec.get("all_passed") is True
    kpis: list[dict] = []
    if gated:
        for row in rec.get("kpis", []):
            item = dict(row)
            item["run_id"] = rec.get("run_id")
            kpis.append(item)
    return {
        "run_id": rec.get("run_id"),
        "demo": rec.get("demo"),
        "company": rec.get("company"),
        "created": rec.get("created"),
        "all_passed": gated,
        "claim_scope": rec.get("claim_scope", "legacy_unverified_method_demo"),
        "operational_approved": False,
        "science": rec.get("science"),
        "science_integrity": rec.get("science_integrity"),
        "refused": rec.get("refused"),
        "provenance": _provenance(rec),
        "checks": rec.get("checks", []),
        "kpis": kpis,
        "artifacts": rec.get("artifacts", {}),
    }


# ----------------------------------------------------------------- gated run tools
@mcp.tool()
def run_workflow(demo: str, params: dict | None = None) -> str:
    """Run one gated decision workflow and store its artifacts. Returns run_id, gates, provenance and KPIs. A refused run returns no KPI numbers."""
    try:
        rec = system.run_workflow(demo, params=params)
    except ValueError as exc:
        return json.dumps({"run_id": None, "error": str(exc)}, ensure_ascii=False)
    return json.dumps(_run_view(rec), ensure_ascii=False, default=float)


@mcp.tool()
def get_run(run_id: str) -> str:
    """Return one stored gated run: run_id, provenance, gates, KPIs, assumptions and artifacts. Refused runs return no KPI numbers."""
    rec = system.load_run(run_id)
    if rec is None:
        return json.dumps({"run_id": run_id, "error": "run not found"}, ensure_ascii=False)
    view = _run_view(rec)
    view.update({
        "decision": rec.get("decision"),
        "contract": rec.get("contract"),
        "verb": rec.get("verb"),
        "objective": rec.get("objective"),
        "owner": rec.get("owner"),
        "approach": rec.get("approach", []),
        "assumptions": rec.get("assumptions", []),
        "pilot": rec.get("pilot"),
        "surface": rec.get("surface"),
        "surface_error": rec.get("surface_error"),
    })
    return json.dumps(view, ensure_ascii=False, default=float)


@mcp.tool()
def list_runs(limit: int = 12) -> str:
    """List recent workflow runs with run_id, gate summary and provenance labels."""
    limit = max(1, min(int(limit), 100))
    rows = []
    for summary in system.list_runs(limit):
        rows.append({
            "run_id": summary.get("run_id"),
            "demo": summary.get("demo"),
            "company": summary.get("company"),
            "created": summary.get("created"),
            "all_passed": summary.get("all_passed") is True,
            "claim_scope": summary.get("claim_scope"),
            "operational_approved": False,
            "refused": summary.get("refused"),
            "checks_passed": summary.get("checks_passed"),
            "checks_total": summary.get("checks_total"),
            "provenance": _provenance(summary),
        })
    return json.dumps({"count": len(rows), "runs": rows}, ensure_ascii=False, default=float)


@mcp.tool()
def compare_runs(run_id_a: str, run_id_b: str) -> str:
    """Compare KPIs of two gated runs of the same workflow. Returns deltas with both run_ids, sources and provenance. Refused runs are not compared."""
    a = system.load_run(run_id_a)
    b = system.load_run(run_id_b)
    missing = [rid for rid, rec in ((run_id_a, a), (run_id_b, b)) if rec is None]
    if missing:
        return json.dumps({"run_ids": [run_id_a, run_id_b], "error": "run not found",
                           "missing": missing}, ensure_ascii=False)
    base = {"run_ids": [run_id_a, run_id_b], "demo": a.get("demo"), "comparable": False}
    if a.get("demo") != b.get("demo"):
        return json.dumps({**base, "error": "runs are from different workflows",
                           "demo_a": a.get("demo"), "demo_b": b.get("demo")}, ensure_ascii=False)
    refused = [rid for rid, rec in ((run_id_a, a), (run_id_b, b)) if not rec.get("all_passed")]
    if refused:
        return json.dumps({**base, "error": "run refused by gates; no gated numbers to compare",
                           "refused_run_ids": refused,
                           "provenance": {"a": _provenance(a), "b": _provenance(b)}},
                          ensure_ascii=False, default=float)
    map_a = {row["key"]: row for row in a.get("kpis", [])}
    map_b = {row["key"]: row for row in b.get("kpis", [])}
    shared_keys = set(map_a) & set(map_b)
    if any(map_a[k].get("unit") != map_b[k].get("unit") for k in shared_keys):
        return json.dumps({**base, "error": "shared KPI units differ"})
    changes = []
    for key in sorted(shared_keys):
        va, vb = float(map_a[key]["value"]), float(map_b[key]["value"])
        changes.append({
            "kpi": key,
            "unit": map_a[key].get("unit") or map_b[key].get("unit"),
            "a": va,
            "b": vb,
            "delta_b_minus_a": round(vb - va, 6),
            "pct_change": round((vb - va) / abs(va) * 100.0, 4) if va != 0 else None,
            "source_a": map_a[key].get("source"),
            "source_b": map_b[key].get("source"),
            "run_id_a": run_id_a,
            "run_id_b": run_id_b,
        })
    return json.dumps({
        **base,
        "comparable": True,
        "claim_scope": "method_demo_comparison_only",
        "data_equivalence_verified": False,
        "operational_approved": False,
        "provenance": {"a": _provenance(a), "b": _provenance(b)},
        "changes": changes,
        "only_in_a": sorted(set(map_a) - set(map_b)),
        "only_in_b": sorted(set(map_b) - set(map_a)),
        "checks": {"a": a.get("checks", []), "b": b.get("checks", [])},
    }, ensure_ascii=False, default=float)


@mcp.tool()
def explain_kpi(run_id: str, kpi: str) -> str:
    """Explain one KPI from a gated run: value, unit, source, run_id, gates, input labels and assumptions. Refused runs return no number."""
    rec = system.load_run(run_id)
    if rec is None:
        return json.dumps({"run_id": run_id, "kpi": kpi, "error": "run not found"}, ensure_ascii=False)
    if not rec.get("all_passed"):
        return json.dumps({
            "run_id": run_id, "kpi": kpi,
            "error": "run refused by gates; no gated number to explain",
            "refused": rec.get("refused"),
            "checks": rec.get("checks", []),
            "provenance": _provenance(rec),
        }, ensure_ascii=False, default=float)
    rows = {row["key"]: row for row in rec.get("kpis", [])}
    row = rows.get(kpi)
    if row is None:
        lowered = {key.lower(): value for key, value in rows.items()}
        row = lowered.get(kpi.lower())
    if row is None:
        return json.dumps({"run_id": run_id, "kpi": kpi, "error": "KPI not found in this run",
                           "available_kpis": sorted(rows)}, ensure_ascii=False)
    return json.dumps({
        "run_id": run_id,
        "kpi": row["key"],
        "value": row["value"],
        "unit": row.get("unit"),
        "source": row.get("source"),
        "claim_scope": rec.get("claim_scope"),
        "operational_approved": False,
        "science_integrity": rec.get("science_integrity"),
        "company": rec.get("company"),
        "demo": rec.get("demo"),
        "decision": rec.get("decision"),
        "verb": rec.get("verb"),
        "objective": rec.get("objective"),
        "provenance": _provenance(rec),
        "checks": rec.get("checks", []),
        "assumptions": rec.get("assumptions", []),
        "artifacts": rec.get("artifacts", {}),
    }, ensure_ascii=False, default=float)


# ----------------------------------------------------------------- data tools
@mcp.tool()
def list_sources() -> str:
    """List the public data sources wired in, and which need an API key."""
    return json.dumps({k: {"source": v["source"], "key": v["key"]} for k, v in REGISTRY.items()})


@mcp.tool()
def get_spot_prices(start: str = "2026-12-01", days: int = 7, area: str = "NO1") -> str:
    """Day-ahead electricity prices (NOK/kWh, hourly) for a Norwegian price area NO1-NO5."""
    return _df(*live.spot_prices(start, days, area))


@mcp.tool()
def get_temperature(station: str = "oslo_blindern", start: str = "2026-11-01", days: int = 14) -> str:
    """Hourly air temperature from met.no Frost (needs FROST_CLIENT_ID, else synthetic)."""
    return _df(*live.temperature(station, start, days))


@mcp.tool()
def get_pv_production(lat: float = 59.91, lon: float = 10.75, kwp: float = 500.0, start: str = "2023-06-01", days: int = 14) -> str:
    """Hourly PV output (kWh) for a plant at lat/lon from EU PVGIS."""
    return _df(*live.pv_production(lat, lon, kwp, year=int(start[:4]), start=start, days=days))


@mcp.tool()
def get_road_objects(type_name: str = "trafikkulykke", kommune: int = 1506, limit: int = 200) -> str:
    """Statens vegvesen NVDB road objects (trafikkulykke, bru, fartsgrense, trafikkmengde, tunnel) for a kommune."""
    return _df(*live.nvdb_objects(type_name, kommune, limit))


@mcp.tool()
def get_traffic_points(county: int = 15) -> str:
    """Traffic registration points for a county number (15 More og Romsdal, 3 Oslo)."""
    return _df(*live.traffic_points(county))


@mcp.tool()
def get_company_registry(name: str = "", orgnr: str = "") -> str:
    """Look a Norwegian company up in Bronnoysund Enhetsregisteret by orgnr or name."""
    rec, src = live.brreg_lookup(orgnr or None, name or None)
    return json.dumps({"source": src, "record": rec}, ensure_ascii=False)


@mcp.tool()
def get_ais_positions(west: float = 2.0, south: float = 59.5, east: float = 6.0, north: float = 62.0) -> str:
    """Latest AIS vessel positions in a bbox from BarentsWatch (needs BW_CLIENT_ID/SECRET)."""
    return _df(*live.barentswatch_ais((west, south, east, north)))


@mcp.tool()
def get_departures(stop_place_id: str = "NSR:StopPlace:58366", n: int = 10) -> str:
    """Next public transport departures from an Entur stop place (default Oslo S)."""
    return _df(*live.entur_departures(stop_place_id, n))


# ----------------------------------------------------------------- company database
@mcp.tool()
def list_companies() -> str:
    """The six event companies, sorted by priority, with their demo solutions."""
    return json.dumps([{"key": k, "name": c["name"], "sector": c["sector"], "priority": c.get("priority"),
                        "solutions": [s for s, ck in COMPANY_OF.items() if ck == k]} for k, c in co.ranked()],
                      ensure_ascii=False)


@mcp.tool()
def company_profile(key: str) -> str:
    """Facts with sources, hypotheses, questions to ask, data sources and solutions for one company key."""
    return json.dumps(co.profile(key), ensure_ascii=False, default=str)


# ----------------------------------------------------------------- solver tools
@mcp.tool()
def plan_routes(lon: list[float], lat: list[float], demand: list[float], capacity: float, n_vehicles: int,
                max_route_km: float = 0.0) -> str:
    """Capacitated VRP. Index 0 is the depot. Returns routes (node indices) and total km."""
    D = distance_matrix(np.array(lon), np.array(lat))
    routes, info = solve_cvrp(D, np.array(demand), capacity, n_vehicles,
                              max_route=max_route_km if max_route_km > 0 else float("inf"))
    return json.dumps({"routes": routes, **{k: v for k, v in info.items()}}, default=float)


@mcp.tool()
def weather_windows(hs_m: list[float], limit_hs: float = 4.5, min_hours: int = 6) -> str:
    """Periods (start_h, end_h) where wave height stays below a limit for at least min_hours."""
    return json.dumps(_windows(np.array(hs_m), limit_hs, min_hours))

@mcp.tool()
def optimise_battery(prices: list[float], load_kw: list[float], pv_kw: list[float] | None = None,
                     cap_kwh: float = 500, p_kw: float = 250, peak_tariff_nok_per_kw: float = 0) -> str:
    """LP battery dispatch: arbitrage + peak shaving. Lists are hourly and equal length."""
    r = battery_dispatch(np.array(prices), np.array(load_kw), None if pv_kw is None else np.array(pv_kw),
                         cap_kwh, p_kw, peak_tariff_nok_per_kw=peak_tariff_nok_per_kw)
    return json.dumps({k: (v.round(3).tolist() if isinstance(v, np.ndarray) else round(float(v), 3)) for k, v in r.items()})


@mcp.tool()
def optimise_portfolio(values: list[float], costs: list[float], budget: float, max_items: int | None = None) -> str:
    """0/1 knapsack MILP: pick items maximising total value under a budget. Returns selected indices."""
    m = knapsack_select(np.array(values), np.array(costs), budget, max_items)
    return json.dumps({"selected": np.flatnonzero(m).tolist(), "value": float(np.array(values)[m].sum()),
                       "cost": float(np.array(costs)[m].sum())})


@mcp.tool()
def optimise_speeds(distance_nm: list[float], window_h: list[float], slack_h: float = 0.0) -> str:
    """Speed per voyage leg minimising fuel under a total-time limit."""
    r = speed_plan(np.array(distance_nm), np.array(window_h), total_slack_h=slack_h)
    return json.dumps({k: v.round(3).tolist() for k, v in r.items()})


# ----------------------------------------------------------------- company tools
def _register(name: str, fn) -> None:
    def tool() -> str:
        return json.dumps(_run_view(system.run_workflow(name)), ensure_ascii=False, default=float)
    tool.__name__ = f"solve_{name}"
    desc = ""
    if fn.__module__:
        module = __import__(fn.__module__, fromlist=["x"])
        lines = (module.__doc__ or "").strip().splitlines()
        desc = lines[0] if lines else ""
    tool.__doc__ = (f"Run the {name} workflow end to end. {desc} "
                    "Returns gated numbers with run_id and provenance; use explain_kpi to cite one number.")
    mcp.tool()(tool)


for _n, _fn in SOLUTIONS.items():
    _register(_n, _fn)


register_tools(mcp)


@mcp.tool()
def verify_scientific_run(run_id: str) -> dict:
    """Recheck declared run output hashes; does not certify physical validity or authorize operation."""
    record = system.load_run(run_id)
    if record is None:
        return {"run_id": run_id, "error": "run not found"}
    return {"run_id": run_id, "claim_scope": record.get("claim_scope"),
            "operational_approved": False, "science": record.get("science"),
            "integrity": record.get("science_integrity"),
            "refused": record.get("refused")}


@mcp.tool()
def probe_source(source: str) -> dict:
    """Check a single registered public source. Never expose raw provider errors or keys."""
    from .config import settings
    from .connectors import probes
    if source not in probes.PROBES:
        return {"error": "Unknown probe", "available": sorted(probes.PROBES)}
    if settings().offline:
        return {"probe": source, "status": "offline"}
    result = probes.run_all([source])[0]
    return {key: result[key] for key in ("probe", "status", "ms")}


@mcp.tool()
def validate_dataset(contract: str, rows: list[dict]) -> dict:
    """Validate up to 5000 supplied records against a connector contract without retaining them."""
    import pandas as pd
    from .contracts import validate_frame
    if not 1 <= len(rows) <= 5000:
        return {"valid": False, "error": "Expected 1 to 5000 rows"}
    frame = pd.DataFrame(rows)
    try:
        if "time" in frame:
            stamps = [pd.Timestamp(t) for t in frame["time"]]
            if any(t.tzinfo is None for t in stamps):
                raise ValueError("Timestamp requires an offset")
            frame["time"] = pd.to_datetime(stamps, utc=True)
        validate_frame(contract, rows[0] if contract == "brreg_lookup" and len(rows) == 1 else frame)
    except (ValueError, TypeError, KeyError) as exc:
        return {"valid": False, "error": type(exc).__name__, "contract": contract}
    return {"valid": True, "contract": contract, "count": len(rows), "field_verified": False}


@mcp.tool()
def decision_card(run_id: str) -> dict:
    """Read the decision, baseline contract and evidence scope of a stored run."""
    run = system.load_run(run_id)
    if not run or not run.get("all_passed"):
        return {"run_id": run_id, "error": "Missing or refused run"}
    card = {k: run.get(k) for k in ("run_id", "decision", "owner", "objective", "claim_scope",
                                    "assumptions", "pilot", "data_inputs", "checks", "contract")}
    card["current_contract"] = system.load_contract(run["contract"])
    return card


@mcp.tool()
def elicit_decision(demo: str, answers: dict) -> dict:
    """Find missing pilot commitments before opening a study."""
    if demo not in SOLUTIONS:
        return {"error": "Unknown workflow"}
    contract = system.load_contract(system.DEMO_META[demo]["contract"])
    required = ("owner", "choice", "review_date", "baseline", "metric", "unit", "evidence_source")
    missing = [key for key in required if not str(answers.get(key) or "").strip()]
    return {"demo": demo, "decision": contract.get("decision"), "missing": missing,
            "candidate_metrics": contract.get("kpis", []), "ready_for_review": not missing}


@mcp.tool()
def open_pilot(run_id: str, answers: dict, confirm: bool = False) -> dict:
    """Preview or explicitly record a local pilot review against an accepted workflow."""
    from .decisions import record_decision
    run = system.load_run(run_id)
    if not run or not run.get("all_passed"):
        return {"error": "Missing or refused run"}
    form = elicit_decision(run["demo"], answers)
    if form["missing"]:
        return form
    metrics = {k["key"]: k["unit"] for k in run["kpis"]}
    if metrics.get(answers["metric"]) != answers["unit"]:
        return {"error": "Select an existing run metric and matching unit", "metrics": metrics}
    if not confirm:
        return {**form, "recorded": False}
    notes = json.dumps({k: answers[k] for k in ("baseline", "evidence_source", "unit")})
    return record_decision(run_id, answers["choice"], answers["owner"], answers["review_date"],
                           kpi=answers["metric"], notes=notes, direction=answers.get("direction"))


@mcp.resource("nbd://ledger/summary")
def ledger_summary() -> str:
    """Aggregate review status without sharing private pilot notes."""
    from .decisions import summary
    return json.dumps(summary(), default=str)


@mcp.resource("nbd://reports/{run_id}")
def stored_report(run_id: str) -> str:
    """Return accepted report metrics through the existing integrity-aware reader."""
    run = system.load_run(run_id)
    if not run or not run.get("all_passed"):
        return json.dumps({"error": "Missing or refused run"})
    return json.dumps(_run_view(run), default=str)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

