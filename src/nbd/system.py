"""System layer: one connected catalog and one auditable workflow runner.

L0-L6 tools already live in connectors, engines, report gates, CLI and MCP.
This module joins them:

    catalog()       every connected capability, tagged by layer and interface
    architecture()  layers, counts and the edges between them
    run_workflow()  run solve_<demo>, compile a Decision Card, verify G0-G6,
                    write report.json + brief.html + result.csv under out/system/
    snapshot()      everything the web console needs in one JSON document

No solver or data source lives here. It is the wiring, and it keeps the
existing rule: a number reaches a brief only after all seven gates pass.
"""

from __future__ import annotations

import importlib.util
import json
import math
from numbers import Real
import os
import platform
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .config import settings
from .connectors import REGISTRY
from .decision import DecisionCard
from .provenance import input_label, overall_level, parse_data_source, real_input_count, provenance_issues
from .report import GATES, Refused, Report, brief_html
from .solutions import SOLUTIONS
from .science.workflow import build_packet, check_packet, effective_parameters, PACKET, INPUT_METADATA, REQUIRED_CHECKS
from .science import parse_json
from .capabilities import REGISTRY as CAPABILITY_REGISTRY

MCP_TOOL_COUNT = 37

LAYERS = (
    {"id": "L0", "key": "sources", "name": "Sources", "verb": "Fetch",
     "tagline": "Live → cache → synthetic",
     "description": "Nine Norwegian and EU sources. Every call falls back to cache, then seeded synthetic data with the same columns."},
    {"id": "L1", "key": "canonical", "name": "Canonical", "verb": "Validate",
     "tagline": "Schemas and cache",
     "description": "Timezone-aware Pandera schemas, a disk cache and a circuit breaker at the data boundary."},
    {"id": "L2", "key": "predict", "name": "Predict", "verb": "Forecast",
     "tagline": "Baseline, then ML",
     "description": "Seasonal-naive baseline first, gradient boosting second, conformal intervals and anomaly scores on top."},
    {"id": "L3", "key": "simulate", "name": "Simulate", "verb": "Replay",
     "tagline": "Shared futures",
     "description": "Monte Carlo with common random numbers, wave-height years and weather windows."},
    {"id": "L4", "key": "optimise", "name": "Optimise", "verb": "Solve",
     "tagline": "HiGHS + OR-Tools",
     "description": "LP and MILP dispatch, routing, regret ladders, split-half verdicts, movement metrics and break-even surfaces."},
    {"id": "L5", "key": "gates", "name": "Gates", "verb": "Verify",
     "tagline": "Report or refuse",
     "description": "G0 card, G1 baseline, G2 feasibility, G3 evaluation, G4 provenance, G5 offline and G6 straddle."},
    {"id": "L6", "key": "deliver", "name": "Deliver", "verb": "Decide",
     "tagline": "Brief, MCP, CLI, web",
     "description": "Ten decision workflows behind one runner, an offline brief per run, a 31-tool MCP server, the CLI and this console."},
)

EDGES = (
    {"from": "L0", "to": "L1", "label": "raw frames"},
    {"from": "L1", "to": "L2", "label": "clean series"},
    {"from": "L2", "to": "L3", "label": "forecast + risk"},
    {"from": "L3", "to": "L4", "label": "shared scenarios"},
    {"from": "L4", "to": "L5", "label": "candidate plan"},
    {"from": "L5", "to": "L6", "label": "gated numbers"},
)

CHECK_LABELS = {
    "G0_card": "Decision card",
    "G1_baseline": "Baseline first",
    "G2_feasibility": "Feasible result",
    "G3_closed_loop": "Honest evaluation",
    "G4_provenance": "Provenance traced",
    "G5_offline": "Offline ready",
    "G6_straddle": "Sensitivity straddles",
}

CONNECTOR_INFO = {
    "spot_prices": ("Day-ahead power prices", "get_spot_prices",
                    "Hourly day-ahead prices in NOK/kWh for price areas NO1-NO5."),
    "temperature": ("Frost temperature", "get_temperature",
                    "Hourly air temperature observations from met.no Frost."),
    "pv_production": ("PVGIS solar output", "get_pv_production",
                      "Hourly rooftop PV production for a location from EU JRC PVGIS."),
    "nvdb_objects": ("NVDB road objects", "get_road_objects",
                     "Accidents, bridges, speed limits and traffic volumes from NVDB v4."),
    "traffic_points": ("Traffic registration points", "get_traffic_points",
                       "Traffic counting points for a county from Trafikdata GraphQL."),
    "traffic_hourly": ("Hourly traffic volumes", "get_traffic_hourly",
                       "Hourly vehicle counts at one traffic registration point."),
    "brreg_lookup": ("Bronnoysund registry", "get_company_registry",
                     "Company records from Enhetsregisteret by name or organisation number."),
    "barentswatch_ais": ("BarentsWatch AIS", "get_ais_positions",
                         "Latest vessel positions for a bounding box along the coast."),
    "entur_departures": ("Entur departures", "get_departures",
                         "Next public transport departures from an Entur stop place."),
}

SOURCE_PROBE = {
    "spot_prices": "prices",
    "pv_production": "pvgis",
    "temperature": "frost",
    "nvdb_objects": "nvdb",
    "traffic_points": "trafikkdata",
    "traffic_hourly": "trafikkdata",
    "brreg_lookup": "brreg",
    "entur_departures": "entur",
    "barentswatch_ais": "barentswatch",
}

DEMO_META = {
    "fusen": {"company": "Solenergi FUSen", "short": "FUSen battery", "contract": "fusen-sizing-01",
              "verb": "CHOOSE", "objective": "maximise battery value next to rooftop PV", "direction": "max"},
    "fusen_install": {"company": "Solenergi FUSen (installation)", "short": "FUSen install", "contract": "fusen-install-01",
                     "verb": "SELECT", "objective": "cut installation waste and handling load without gaming quality", "direction": "max"},
    "glitre": {"company": "Glitre Nett", "short": "Glitre Nett", "contract": "glitre-forecast-01",
               "verb": "DISPATCH", "objective": "cut overload and regret on a constrained feeder", "direction": "min"},
    "glitre_choices": {"company": "Glitre Nett (choices)", "short": "Glitre choices", "contract": "glitre-flex-01",
                       "verb": "CHOOSE", "objective": "pick the cheapest feeder option under uncertainty", "direction": "min"},
    "vegvesen": {"company": "Statens vegvesen", "short": "Statens vegvesen", "contract": "vegvesen-risk-01",
                 "verb": "SELECT", "objective": "maximise avoided accidents within the safety budget", "direction": "max"},
    "vegvesen_winter": {"company": "Statens vegvesen (winter)", "short": "Vegvesen winter", "contract": "vegvesen-winter-01",
                        "verb": "ROUTE", "objective": "cut plough km and clear priority roads sooner", "direction": "min"},
    "statsbygg": {"company": "Statsbygg", "short": "Statsbygg", "contract": "statsbygg-retrofit-01",
                  "verb": "SELECT", "objective": "maximise energy saved under the retrofit budget", "direction": "max"},
    "siemens": {"company": "Siemens", "short": "Siemens", "contract": "siemens-alarm-01",
                "verb": "DETECT", "objective": "extend alarm lead time without false alarms", "direction": "max"},
    "grieg": {"company": "Grieg", "short": "Grieg", "contract": "grieg-fuel-01",
              "verb": "SPEED", "objective": "cut voyage fuel inside the schedule", "direction": "min"},
    "grieg_offshore": {"company": "Grieg (offshore)", "short": "Grieg offshore", "contract": "grieg-fuel-01",
                       "verb": "SPEED", "objective": "cut PSV fuel inside the weather deadline", "direction": "min"},
}

# One small, real sensitivity surface per workflow. G6 passes only when the
# outcome is not constant across the grid (lookup() would otherwise return a
# confident answer carrying no information).
SURFACES = {
    "fusen": {"param": "cap_kwh", "unit": "kWh", "values": [200.0, 400.0, 800.0],
              "kpi": "net_saving_nok_window", "kpi_unit": "NOK/window",
              "label": "Battery size vs window saving after wear"},
    "fusen_install": {"param": "incentive_share", "unit": "share", "values": [0.0, 0.2, 0.4],
                     "kpi": "net_benefit_nok", "kpi_unit": "NOK",
                     "label": "Worker gain-share vs net benefit"},
    "glitre": {"param": "feeder_limit_kw", "unit": "kW", "values": [900.0, 1200.0, 1500.0],
               "kpi": "energy_over_limit_after_kwh", "kpi_unit": "kWh",
               "label": "Feeder limit vs energy still over limit"},
    "glitre_choices": {"param": "reinforce_mnok", "unit": "MNOK", "values": [8.0, 14.0, 24.0],
                       "kpi": "cheapest_option", "kpi_unit": "option", "winner": True,
                       "label": "Reinforcement cost vs cheapest feeder option"},
    "vegvesen": {"param": "budget_mnok", "unit": "MNOK", "values": [20.0, 60.0, 120.0],
                 "kpi": "avoided_accidents_5y_optimised", "kpi_unit": "accidents / 5 yr",
                 "label": "Safety budget vs avoided accidents"},
    "vegvesen_winter": {"param": "n_trucks", "unit": "trucks", "values": [3, 5, 7],
                        "kpi": "km_saved_pct", "kpi_unit": "%", "fixed": {"fast": True},
                        "label": "Truck count vs route km saved"},
    "statsbygg": {"param": "budget_mnok", "unit": "MNOK", "values": [40.0, 120.0, 200.0],
                  "kpi": "saving_gwh_optimised", "kpi_unit": "GWh/yr",
                  "label": "Retrofit budget vs energy saved"},
    "siemens": {"param": "seed", "unit": "seed", "values": [6, 7, 8],
                "kpi": "mean_lead_time_h_ml", "kpi_unit": "h",
                "label": "Data draw vs ML alarm lead time"},
    "grieg": {"param": "slack_h", "unit": "h", "values": [2.0, 6.0, 10.0],
              "kpi": "fuel_saving_pct", "kpi_unit": "%",
              "label": "Schedule slack vs fuel saved"},
    "grieg_offshore": {"param": "n_winters", "unit": "winters", "values": [40, 80, 120],
                       "kpi": "fuel_saving_vs_fast_t", "kpi_unit": "t / voyage",
                       "label": "Simulated winters vs fuel saved"},
}


# --------------------------------------------------------------------- helpers
def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _project_base() -> Path:
    for base in (Path(__file__).resolve().parents[2], Path.cwd()):
        if (base / "problems").is_dir() or (base / "docs").is_dir():
            return base
    return Path.cwd()


@lru_cache(maxsize=32)
def _load_contract_file(path_str: str) -> dict[str, Any]:
    path = Path(path_str)
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_contract(name: str) -> dict[str, Any]:
    return _load_contract_file(str(_project_base() / "problems" / f"{name}.yaml"))


def _connector_status(key: str | None) -> tuple[str, str]:
    if not key:
        return "connected", ""
    if key == "ENTUR_CLIENT_NAME":
        return "connected", "default client name"
    names = [n.strip() for n in key.split(",") if n.strip()]
    missing = [n for n in names if not os.getenv(n)]
    if missing:
        return "needs_key", ", ".join(missing)
    return "connected", ""


def source_level(label: str) -> str:
    """Collapse a per-input provenance string to live / cache / synthetic."""
    text = (label or "").lower()
    if "synthetic" in text:
        return "synthetic"
    if "cache" in text:
        return "cache"
    if "live" in text:
        return "live"
    return "labelled"


def _unit_for(key: str) -> str:
    k = key.lower()
    if k.endswith("_min"):
        return "min"
    if k == "fleet_hours_optimised":
        return "h"
    if k == "equivalent_full_cycles":
        return "cycles"
    if k.endswith("_per_asset_month"):
        return "events / asset-month"
    if k.endswith("_kg_per_kwp"):
        return "kg/kWp"
    if k.endswith("_kg"):
        return "kg"
    if k.endswith("_per_panel"):
        if "handling_dose" in k:
            return "kg-reps/panel"
        return "m/panel" if "travel" in k else "per panel"
    if k.endswith("_kappa"):
        return "kappa"
    if k.endswith("_icc"):
        return "ICC"
    if k.endswith("_corr"):
        return "corr"
    if k.endswith("_hours_saved"):
        return "h"
    if k.endswith("_codes"):
        return "codes"
    if k == "saving_nok_per_year_est":
        return "NOK/yr"
    if k == "saving_mnok_per_year_optimised":
        return "MNOK/yr"
    if k.endswith("_mnok_year"):
        return "MNOK/yr"
    if k.endswith("_t_per_year_optimised"):
        return "t CO2/yr"
    if k.endswith("_nok_per_year"):
        return "NOK/yr"
    if k.endswith("_nok_per_kwh"):
        return "NOK/kWh"
    if k.endswith("_nok_per_kw"):
        return "NOK/kW"
    if "_nok_" in k or k.endswith("_nok"):
        return "NOK"
    if k.endswith("_mnok"):
        return "MNOK"
    if k.endswith("_eur"):
        return "EUR"
    if k.endswith("_pct"):
        return "%"
    if "_gwh" in k:
        return "GWh/yr"
    if "_kwh" in k:
        return "kWh"
    if "_mwh" in k:
        return "MWh"
    if k.endswith("_kwp"):
        return "kWp"
    if "_kw" in k:
        return "kW"
    if k.endswith("_nm"):
        return "nm"
    if "_co2_" in k or "_co2" in k:
        return "t CO2"
    if "_fuel_t_mean" in k:
        return "t"
    if k.endswith("_t"):
        return "t"
    if "_lead_time_h" in k or "_dp_wait_h_mean" in k:
        return "h"
    if k.endswith("_h"):
        return "h"
    if "_share" in k:
        return "share (0-1)"
    if k in ("ci_low", "ci_high"):
        return "MNOK"
    if k.startswith("hours_"):
        return "hours"
    if "accidents" in k:
        return "accidents"
    if k.startswith("segments_"):
        return "segments"
    if k == "assets":
        return "assets"
    if "_violations" in k:
        return "count"
    if "_km" in k:
        return "km"
    return "value"


# --------------------------------------------------------------------- catalog
def _tool(tool_id: str, name: str, layer: str, kind: str, description: str,
          code: str, *, status: str = "connected", mcp: bool = False,
          note: str = "", **extra: Any) -> dict[str, Any]:
    out = {"id": tool_id, "name": name, "layer": layer, "kind": kind,
           "description": description, "code": code, "status": status,
           "mcp": bool(mcp), "note": note}
    out.update(extra)
    return out


def catalog() -> list[dict[str, Any]]:
    """All connected capabilities, in pipeline order."""
    tools: list[dict[str, Any]] = []

    # L0 - data connectors
    for key, meta in REGISTRY.items():
        label, mcp_name, desc = CONNECTOR_INFO.get(
            key, (key.replace("_", " ").title(), f"get_{key}", f"Connector to {meta['source']}."))
        status, missing = _connector_status(meta["key"])
        tools.append(_tool(
            mcp_name, label, "L0", "Source", desc, f"live.{key}", status=status, mcp=True,
            note=(f"Needs {missing}" if status == "needs_key" else "Keyless" if not meta["key"] else "Key configured"),
            key=meta["key"] or "", source=meta["source"], connector=key, probe=SOURCE_PROBE.get(key, ""),
        ))

    # L1 - canonical data
    tools += [
        _tool("cached_http", "Cached HTTP layer", "L1", "Data",
              "Live request first, cache on disk, then hand control back for the synthetic fallback.",
              "core.http.get_json", note="Live -> cache -> synthetic"),
        _tool("circuit_breaker", "Circuit breaker", "L1", "Data",
              "Stop calling a failing endpoint for five minutes after three failures.",
              "core.circuit.CIRCUIT", note="3 failures -> 5 min cooldown"),
        _tool("schema_temperature", "Temperature schema", "L1", "Data",
              "Pandera schema for timezone-aware hourly temperature frames; a changed API fails loudly.",
              "schemas.validate_temperature", note="Fail-loud boundary"),
        _tool("schema_spot_prices", "Spot price schema", "L1", "Data",
              "Pandera schema for timezone-aware hourly day-ahead prices.",
              "schemas.validate_spot_prices", note="Fail-loud boundary"),
        _tool("problem_contracts", "Problem contracts", "L1", "Data",
              "YAML contracts that define the decision, decider, options, scenarios and KPIs per workflow.",
              "problems/*.yaml", note=f"{len(SOLUTIONS)} contracts"),
        _tool("data_contracts", "Connector data contracts", "L1", "Data",
              "Pandera contracts for every connector output; a changed API fails loudly at the boundary.",
              "contracts.validate_and_store", note="Fail-loud boundary"),
        _tool("timestamped_cache", "Timestamped Parquet cache", "L1", "Data",
              "Validated connector frames land in timestamped Parquet snapshots with a manifest of source and time.",
              "contracts.load_latest_frame", note="Parquet + manifest"),
        _tool("drift_alerts", "Schema drift alerts", "L1", "Data",
              "Compare each validated frame with the last accepted schema; record added columns, removed columns and dtype changes.",
              "contracts.drift_events", note="Drift event log"),
    ]

    # L2 - predict
    tools += [
        _tool("seasonal_naive", "Seasonal-naive baseline", "L2", "Model",
              "Same hour last week: the honest baseline every forecast must beat.",
              "engines.forecast.seasonal_naive", note="Baseline first"),
        _tool("gbm_forecast", "Gradient-boosted forecast", "L2", "Model",
              "HistGradientBoosting on 24 h and 168 h lags, calendar features and weather.",
              "engines.forecast.gbm_forecast"),
        _tool("conformal_band", "Conformal interval", "L2", "Model",
              "Split-conformal band from held-out residuals with distribution-free marginal coverage.",
              "engines.regret.conformal_band"),
        _tool("rolling_z", "Rolling z-score", "L2", "Model",
              "Explainable per-signal anomaly score against a shifted rolling window.",
              "engines.anomaly.rolling_z"),
        _tool("health_scores", "IsolationForest health score", "L2", "Model",
              "Joint anomaly score across signals, trained on the assumed-healthy period of each asset.",
              "engines.anomaly.health_scores"),
    ]

    # L3 - simulate
    tools += [
        _tool("run_ensemble", "Monte Carlo ensemble", "L3", "Simulation",
              "Run every option on the same scenarios with common random numbers and paired bootstrap intervals.",
              "engines.ensemble.run_ensemble", note="Common random numbers"),
        _tool("synthetic_hs", "Synthetic weather years", "L3", "Simulation",
              "AR(1) log wave-height series for North Sea winter stress tests.",
              "engines.weather.synthetic_hs"),
        _tool("weather_windows", "Weather windows", "L3", "Simulation",
              "Contiguous periods where wave height stays below a limit long enough to work.",
              "engines.weather.weather_windows", mcp=True),
        _tool("psv_effect", "PSV wave bands", "L3", "Simulation",
              "Sourced supply-vessel speed loss, service factor and wait-on-weather bands.",
              "vendor.offsim.operability.psv_effect", note="Gribkovskaia 2022"),
    ]

    # L4 - optimise and evaluate
    tools += [
        _tool("battery_dispatch", "Battery dispatch LP", "L4", "Solver",
              "HiGHS LP for arbitrage, peak shaving and import limits with state-of-charge tracking.",
              "engines.optimise.battery_dispatch", mcp=True),
        _tool("knapsack_select", "Portfolio knapsack MILP", "L4", "Solver",
              "HiGHS 0/1 MILP that selects the best measure or retrofit portfolio under a budget.",
              "engines.optimise.knapsack_select", mcp=True),
        _tool("speed_plan", "Speed plan LP", "L4", "Solver",
              "Convex speed choice across voyage legs under one total-time budget.",
              "engines.optimise.speed_plan", mcp=True),
        _tool("solve_cvrp", "Capacitated routing", "L4", "Solver",
              "OR-Tools guided local search for CVRP, with a nearest-neighbour + 2-opt fallback.",
              "engines.routing.solve_cvrp", mcp=True,
              note="OR-Tools" if _has_module("ortools") else "Fallback heuristic"),
        _tool("regret_ladder", "Closed-loop regret ladder", "L4", "Evaluation",
              "Plan on a forecast and pay on the truth; compare oracle, model, naive and persistence.",
              "engines.regret.ladder", note="Forecast value in NOK"),
        _tool("crossing_probability", "Crossing probability", "L4", "Evaluation",
              "Empirical probability that a value passes a limit, from held-out residuals.",
              "engines.regret.crossing_probability"),
        _tool("select_and_confirm", "Split-half verdict", "L4", "Evaluation",
              "Select a winner on half the scenarios and confirm it on the untouched half, Holm-corrected.",
              "engines.verdict.select_and_confirm"),
        _tool("break_even_surface", "Break-even surface", "L4", "Evaluation",
              "Look up a precomputed grid offline and refuse a surface whose outcome never changes.",
              "engines.verdict.sweep_lookup", note="G6 straddle"),
        _tool("workflow_backtest", "Last-winter backtests", "L4", "Evaluation",
              "Backtest every workflow on a seeded last-winter benchmark; publish regret and calibration next to the demo.",
              "backtest.backtest_all", note="Synthetic method check"),
        _tool("motion_metrics", "Movement and waste metrics", "L4", "Evaluation",
              "Movement codebook, motion waste share, handling dose, rater agreement (kappa, ICC) and sensor validation.",
              "engines.motion", note="Diagnostic, not a pay metric"),
    ]

    # L5 - gates and decision products
    tools += [
        _tool("decision_card", "Decision Card", "L5", "Gate",
              "Capture decision, owner, verb, baseline and sourced parameters; refuse missing units.",
              "decision.DecisionCard"),
        _tool("gates_report", "Seven-gate report", "L5", "Gate",
              "G0-G6: schema, baseline, feasibility, evaluation, provenance, offline and straddle. Write report.json or refuse.",
              "report.Report", note="No gate, no number"),
        _tool("evals_grade", "Deterministic evals grader", "L5", "Gate",
              "Grade every demo on finite KPIs, source labels, assumptions, pilot and three-layer approach.",
              "evals.grade"),
        _tool("brief_html", "Offline brief renderer", "L5", "Deliverable",
              "Render one self-contained HTML brief from report.json only, with no network assets.",
              "report.brief_html"),
        _tool("followup", "48-hour follow-up", "L5", "Deliverable",
              "Draft the follow-up from sourced parameters and report entries only.",
              "decision.followup"),
        _tool("eval_gate", "CI eval gate", "L5", "Gate",
              "Run the last-winter backtests and refuse a workflow whose regret or calibration leaves its allowed band.",
              "evals.backtest.run_gate", note="CI gate"),
        _tool("decision_ledger", "Decision ledger", "L5", "Gate",
              "Store a gated choice, owner, review date and real outcome; compute measured regret when the review date closes.",
              "decisions.record_decision", note="Review date + measured regret"),
    ]

    # L6 - workflows and interfaces
    for name, meta in DEMO_META.items():
        contract = load_contract(meta["contract"])
        decision = contract.get("decision", meta["objective"])
        tools.append(_tool(
            f"solve_{name}", meta["short"], "L6", "Workflow",
            f"{decision}. Verb {meta['verb']}; {meta['objective']}.",
            f"solve_{name}", mcp=True, note=f"{meta['verb']} · {meta['contract']}",
            demo=name, verb=meta["verb"], contract=meta["contract"],
        ))
    mcp_ready = _has_module("mcp")
    tools += [
        _tool("nbd-cli", "nbd CLI", "L6", "Interface",
              "Run demos, gated workflows, probes, data pulls and this console from one command line.",
              "nbd", note="Terminal"),
        _tool("nbd-mcp", "MCP server", "L6", "Interface",
              "Thirty-seven tools over stdio for Claude Desktop and Claude Code: sources, solvers, companies, gated workflow runs and citations.",
              "nbd-mcp", status="connected" if mcp_ready else "needs_extra",
              note=f"{MCP_TOOL_COUNT} tools" if mcp_ready else "Install extra: mcp"),
        _tool("nbd-web", "Web control plane", "L6", "Interface",
              "This console: architecture, catalog, live probes and gated workflow runs over local HTTP.",
              "nbd serve", note="Browser"),
    ]
    tools.extend([
        _tool("winter_material", "Winter service and salt balance", "L3", "Simulation",
              "Inspect modeled treatment mass, shift timing and hopper deficits.", "/labs#vegvesen_winter"),
        _tool("winter_storm", "Storm replay", "L3", "Simulation",
              "Compare three treatments over paired synthetic forecast draws.", "/labs#storm"),
        _tool("safety_effect", "Intervention sensitivity", "L4", "Evaluation",
              "Inspect fixed-portfolio benefit under low and high effect assumptions.", "/labs#vegvesen"),
        _tool("battery_window", "Dispatch ledger", "L3", "Simulation",
              "Trace hourly imports, price inputs, charge and wear.", "/labs#fusen"),
        _tool("battery_finance", "Lifecycle economics", "L4", "Evaluation",
              "Discount independent annual assumptions and replacement costs.", "/labs#finance"),
        _tool("installation_queue", "Shared hoist", "L3", "Simulation",
              "Trace crew wait, lift and installation events.", "/labs#hoist"),
    ])
    for model, title, desc in (
        ("winter", "Winter control room", "Directed Molde sample, eight policies, forecast and failed truck replay"),
        ("safety", "Road safety study", "Held-out risk comparison, severity and measure-specific allocations"),
        ("solar", "Annual PV study", "Customer interval data, lifecycle and alternative designs"),
        ("install", "Team flow study", "Paired roof layouts, crane scheduling and material balance"),
    ):
        tools.append(_tool("study_" + model, title, "L4", "Research", desc,
                           "/workspaces#" + model, status="experimental",
                           note="Unvalidated. Requires a separate research packet."))
    return tools


def architecture(tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    tools = catalog() if tools is None else tools
    layers = []
    for layer in LAYERS:
        members = [t for t in tools if t["layer"] == layer["id"]]
        layers.append({
            **layer,
            "tool_count": len(members),
            "ready_count": sum(t["status"] == "connected" for t in members),
            "tools": [t["id"] for t in members],
        })
    return {"layers": layers, "connections": [dict(e) for e in EDGES]}


def source_catalog() -> list[dict[str, Any]]:
    rows = []
    for key, meta in REGISTRY.items():
        label, _, desc = CONNECTOR_INFO.get(key, (key.replace("_", " ").title(), "", ""))
        status, missing = _connector_status(meta["key"])
        rows.append({
            "id": key, "name": label, "source": meta["source"], "description": desc,
            "key": meta["key"] or "", "status": status, "missing": missing,
            "probe": SOURCE_PROBE.get(key, ""),
        })
    return rows


# ---------------------------------------------------------------------- demos
def demo_catalog() -> list[dict[str, Any]]:
    rows = []
    for i, (name, meta) in enumerate(DEMO_META.items(), start=1):
        contract = load_contract(meta["contract"])
        rows.append({
            "id": name, "index": i, "tool": f"solve_{name}", "company": meta["company"],
            "short": meta["short"], "contract": meta["contract"],
            "decision": contract.get("decision", meta["objective"]),
            "description": contract.get("description", meta.get("description", "")),
            "capabilities": list(contract.get("capabilities", [])),
            "decider": contract.get("decider", "team"), "verb": meta["verb"],
            "objective": meta["objective"], "options": contract.get("options", []),
            "kpis": contract.get("kpis", []), "pilot": contract.get("pilot", ""),
            "data": contract.get("data", {}).get("entities", []),
        })
    return rows


# ------------------------------------------------------------------- workflow
def _decision_card(demo: str, contract: dict[str, Any], result) -> DecisionCard:
    meta = DEMO_META[demo]
    return DecisionCard(
        company=result.company,
        decision=contract.get("decision", meta["objective"]),
        owner=contract.get("decider", "team"),
        cadence="on demand",
        verb=meta["verb"],
        objective=meta["objective"],
        unit="decision KPI",
        direction=meta["direction"],
        hard=list(contract.get("constraints", [])),
        baseline=result.approach[0] if result.approach else "",
        kpi=", ".join(contract.get("kpis", list(result.kpis)[:4])),
        pilot=result.pilot,
        data_ask=list(contract.get("data", {}).get("entities", [])),
    )


def _build_surface(demo: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = SURFACES[demo]
    fn = SOLUTIONS[demo]
    rows: list[dict[str, Any]] = []
    for value in spec["values"]:
        kwargs = dict(spec.get("fixed", {}))
        kwargs.update(params or {})
        kwargs[spec["param"]] = value
        result = fn(**kwargs)
        if spec.get("winner"):
            costs = {k.removesuffix("_cost_mnok_year"): float(v)
                     for k, v in result.kpis.items() if k.endswith("_cost_mnok_year")}
            if not costs or not all(math.isfinite(v) for v in costs.values()):
                raise ValueError("non-finite or missing option costs")
            winner = min(costs, key=costs.get)
            row = {spec["param"]: value, spec["kpi"]: winner,
                   "winner_cost_mnok_year": round(costs[winner], 4)}
        else:
            if demo == "vegvesen_winter" and (spec["kpi"] not in result.kpis or
                    any(result.kpis.get(flag) != 1 for flag in
                        ("baseline_feasible", "optimised_feasible", "priority_plan_feasible"))):
                rows.append({spec["param"]: value, spec["kpi"]: None,
                             "status": "abstain", "reason": "infeasible or incomplete comparison"})
                continue
            outcome = float(result.kpis[spec["kpi"]])
            if not math.isfinite(outcome):
                raise ValueError("non-finite sensitivity outcome")
            row = {spec["param"]: value, spec["kpi"]: round(outcome, 4)}
        rows.append(row)
    distinct = len({str(r[spec["kpi"]]) for r in rows if r[spec["kpi"]] is not None})
    return {
        "param": spec["param"], "unit": spec["unit"], "values": list(spec["values"]),
        "kpi": spec["kpi"], "kpi_unit": spec["kpi_unit"], "label": spec["label"],
        "kind": "winner" if spec.get("winner") else "numeric",
        "fixed_overrides": {k: v for k, v in spec.get("fixed", {}).items() if k not in (params or {})},
        "rows": rows, "distinct_outcomes": distinct,
    }


def _surface_detail(surface: dict[str, Any] | None, error: str | None) -> tuple[bool, str]:
    if surface is None:
        return False, f"Sensitivity sweep failed: {error or 'no surface'}"
    rows = surface["rows"]
    distinct = surface["distinct_outcomes"]
    passed = distinct >= 2
    if surface["kind"] == "winner":
        winners = ", ".join(f"{r[surface['param']]:g} -> {r[surface['kpi']]}" for r in rows)
        detail = f"{surface['label']}: {winners}."
    else:
        vals = [r[surface["kpi"]] for r in rows if r[surface["kpi"]] is not None]
        detail = f"{surface['label']}: {len(vals)}/{len(rows)} feasible points, {distinct} distinct outcomes."
        if vals:
            detail += f" Range: {min(vals):,.4g} to {max(vals):,.4g} {surface['kpi_unit']}."
    if not passed:
        detail = "Insufficient distinct feasible outcomes. " + detail
    return passed, detail


def _result_inputs(result) -> list[dict[str, Any]]:
    """Per-input provenance from the solution, or parsed from an older data_source string."""
    raw = getattr(result, "data_inputs", None) or []
    inputs: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("key"):
            continue
        inputs.append({
            "key": str(item["key"]),
            "label": str(item.get("label") or item["key"]),
            "level": str(item.get("level") or "synthetic"),
            "source": str(item.get("source") or ""),
            "rows": int(item.get("rows") or 0),
            "note": str(item.get("note") or ""),
        })
    return inputs or parse_data_source(result.data_source)


def _gates(demo: str, contract: dict[str, Any], result, card: DecisionCard,
           elapsed: float, surface: dict[str, Any] | None, surface_error: str | None,
           inputs: list[dict[str, Any]] | None = None) -> Report:
    """Populate G0-G6 from evidence in this run. No gate is hard-coded to True."""
    inputs = inputs or []
    level = overall_level(inputs, result.data_source)
    rep = Report("pending", result.company, level, data_inputs=inputs)

    # G0: the Decision Card is complete and its verb/direction/unit are valid.
    violations = card.violations()
    rep.gate("G0_card", not violations,
             f"Card valid: {card.verb} · {card.direction} · {card.owner} · {len(result.kpis)} KPIs."
             if not violations else "; ".join(violations))

    # G1: a stated baseline exists before the model/optimiser layers.
    baseline_step = next((a for a in result.approach if a.lower().startswith("baseline")), "")
    rep.gate("G1_baseline", bool(baseline_step) and len(result.kpis) >= 2,
             baseline_step if baseline_step else "No baseline step in approach.")

    # G2: numbers are finite, the table exists, and internal invariants hold.
    finite = bool(result.kpis) and all(isinstance(v, Real) and not isinstance(v, bool) and math.isfinite(float(v)) for v in result.kpis.values())
    rows = 0 if result.table is None else len(result.table)
    issues: list[str] = []
    k = result.kpis
    if demo == "vegvesen_winter":
        for flag in ("baseline_feasible", "optimised_feasible", "priority_plan_feasible"):
            if flag in k and k[flag] != 1:
                issues.append(f"{flag}: plan is infeasible or incomplete")
    if k.get("soc_violations", 0) > 0:
        issues.append(f"{int(k['soc_violations'])} state-of-charge violations")
    if "ci_low" in k and "ci_high" in k and float(k["ci_low"]) > float(k["ci_high"]):
        issues.append("confidence interval reversed")
    if "best_wins_share" in k and not (0.0 <= float(k["best_wins_share"]) <= 1.0):
        issues.append("win share outside [0, 1]")
    if "saving_ci_low_t" in k and "saving_ci_high_t" in k and float(k["saving_ci_low_t"]) > float(k["saving_ci_high_t"]):
        issues.append("saving interval reversed")
    rep.gate("G2_feasibility", finite and rows > 0 and not issues,
             f"{len(k)} finite KPIs; table has {rows} rows." if finite and rows > 0 and not issues
             else "; ".join(issues) or "non-finite KPI or empty table")

    # G3: any closed-loop claim must satisfy its own bounds; method demos must not claim one.
    closed = False
    eval_issues: list[str] = []
    if {"cost_oracle_nok", "cost_model_nok", "cost_naive_nok"} <= set(k):
        closed = True
        if float(k["cost_oracle_nok"]) > min(float(k["cost_model_nok"]), float(k["cost_naive_nok"])) + 1e-6:
            eval_issues.append("oracle is not the lower bound")
        if float(k.get("regret_model_nok", 0.0)) < -1e-6:
            eval_issues.append("negative regret")
        if float(k.get("capture_share_model", 0.0)) > 1.0 + 1e-6:
            eval_issues.append("capture share above 1")
    if "best_wins_share" in k:
        closed = True
    if "saving_ci_low_t" in k and "saving_ci_high_t" in k:
        closed = True
        if not (float(k["saving_ci_low_t"]) <= float(k["fuel_saving_vs_fast_t"]) <= float(k["saving_ci_high_t"])):
            eval_issues.append("saving outside its confidence interval")
    claims_closed = any("closed loop" in a.lower() or "closed-loop" in a.lower() for a in result.approach)
    if claims_closed and not closed:
        eval_issues.append("approach claims closed loop without ladder KPIs")
    if eval_issues:
        eval_detail = "; ".join(eval_issues)
    elif closed:
        eval_detail = "Closed-loop or paired evidence checked against its bounds."
    else:
        eval_detail = "Method demo: no closed-loop claim; assumptions state what is estimated."
    rep.gate("G3_closed_loop", not eval_issues, eval_detail)

    # G4: every KPI has a source label tied to the run's provenance string.
    g4_detail = f"{len(k)} KPIs traced to: {result.data_source}"
    if inputs:
        g4_detail += f"; {real_input_count(inputs)} of {len(inputs)} inputs live or cached"
    provenance_errors = provenance_issues(result.data_source, inputs)
    rep.gate("G4_provenance", not provenance_errors, "; ".join(provenance_errors) if provenance_errors else g4_detail)

    # G5: table-speed budget and a self-contained brief.
    rep.gate("G5_offline", elapsed < 60.0,
             f"Completed in {elapsed:.2f} s (< 60 s budget); brief carries no network assets."
             if elapsed < 60.0 else f"Run took {elapsed:.1f} s, over the 60 s table budget.")

    # G6: the sensitivity surface must produce at least two distinct outcomes.
    passed, detail = _surface_detail(surface, surface_error)
    rep.gate("G6_straddle", passed, detail)
    return rep


def _has_external_assets(brief: str) -> bool:
    from html.parser import HTMLParser
    from urllib.parse import urlsplit

    class AssetParser(HTMLParser):
        external = False

        def handle_starttag(self, tag, attrs):
            for key, value in attrs:
                if value and key in {"src", "href", "poster", "data", "action"}:
                    parsed = urlsplit(value.strip())
                    if parsed.scheme in {"http", "https"} or parsed.netloc:
                        self.external = True

    parser = AssetParser()
    parser.feed(brief)
    return parser.external


def _safe_run_id(value: str) -> bool:
    return bool(value) and all(c.isalnum() or c in "-_" for c in value)


def _artifact_urls(run_id: str, files: list[str]) -> dict[str, str]:
    return {name.replace(".", "_"): f"/artifacts/{run_id}/{name}" for name in files}


def run_workflow(demo: str, params: dict[str, Any] | None = None, *, with_surface: bool = True) -> dict[str, Any]:
    """Run one decision workflow end to end and write a gated artifact folder."""
    if demo not in SOLUTIONS:
        raise ValueError(f"unknown workflow {demo!r}; choose from {', '.join(SOLUTIONS)}")
    meta = DEMO_META[demo]
    contract = load_contract(meta["contract"])

    effective = effective_parameters(SOLUTIONS[demo], params)
    started = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    result = SOLUTIONS[demo](**effective)
    elapsed = time.perf_counter() - t0
    inputs = _result_inputs(result)
    level = overall_level(inputs, result.data_source)
    run_id = f"{demo}-{started:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    created = started.isoformat(timespec="seconds").replace("+00:00", "Z")

    card = _decision_card(demo, contract, result)

    surface, surface_error = None, None
    if with_surface:
        try:
            surface = _build_surface(demo, params)
        except Exception as exc:  # a failed sweep fails G6, never passes silently
            surface_error = f"{type(exc).__name__}: {exc}"

    elapsed = time.perf_counter() - t0  # include the entire sensitivity run
    rep = _gates(demo, contract, result, card, elapsed, surface, surface_error, inputs)
    rep.run_id = run_id

    kpi_rows = []
    report = None
    refused = None
    try:
        for key, value in result.kpis.items():
            src = f"{result.data_source}; nbd.solutions.{demo} ; run {run_id}"
            unit = _unit_for(key)
            rep.add(key, value, unit, src)
            kpi_rows.append({"key": key, "run_id": run_id, "value": round(float(value), 6), "unit": unit, "source": src})
        report = rep.build()
    except Refused as exc:
        refused = str(exc)
        kpi_rows = []

    brief = brief_html(report, card) if report else None
    if brief is not None and _has_external_assets(brief):
        rep.gate("G5_offline", False, "Brief references an external network asset.")
        report, brief = None, None
        kpi_rows = []
        try:
            rep.build()
        except Refused as exc:
            refused = str(exc)

    checks = [{"id": g, "label": CHECK_LABELS[g], "passed": bool(rep.gates[g]["passed"]),
               "detail": rep.gates[g]["detail"]} for g in GATES]

    run_dir = settings().out_dir / "system" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    files = []
    if report is not None:
        (run_dir / "result.json").write_text(json.dumps(result.summary(), indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        (run_dir / "card.json").write_text(card.to_json(), encoding="utf-8")
        files.extend(["result.json", "card.json"])
        if result.table is not None:
            result.table.to_csv(run_dir / "result.csv", index=False)
            files.append("result.csv")
        (run_dir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        files.append("report.json")
    if brief is not None:
        (run_dir / "brief.html").write_text(brief, encoding="utf-8")
        files.append("brief.html")

    output_files = files + ([INPUT_METADATA, PACKET] if report else [])
    record = {
        "run_id": run_id, "demo": demo, "tool": f"solve_{demo}",
        "company": result.company, "short": meta["short"],
        "problem": result.problem, "decision": contract.get("decision", meta["objective"]),
        "contract": meta["contract"], "verb": meta["verb"], "objective": meta["objective"],
        "owner": contract.get("decider", "team"), "created": created,
        "runtime_s": round(elapsed, 3), "data_source": result.data_source,
        "claim_scope": "method_demo_only", "operational_approved": False,
        "parameters": effective,
        "data_level": level, "data_inputs": inputs,
        "approach": result.approach if report else [], "assumptions": result.assumptions if report else [], "pilot": result.pilot if report else "",
        "kpis": kpi_rows if report is not None else [], "checks": checks,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "all_passed": report is not None, "refused": refused,
        "surface": surface if report is not None else None, "surface_error": surface_error,
        "table": {
            "rows": 0 if report is None or result.table is None else len(result.table),
            "columns": [] if report is None or result.table is None else [str(c) for c in result.table.columns],
        },
        "artifacts": _artifact_urls(run_id, output_files + ["workflow.json"]),
        "run_dir": str(run_dir),
    }
    if report is not None:
        record["science"] = build_packet(run_dir, demo, effective, inputs, kpi_rows, files, record)
    else:
        record["science"] = None
    # Publish the workflow record last; incomplete runs have no loadable index.
    tmp_record = run_dir / ".workflow.json.tmp"
    tmp_record.write_text(json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp_record.replace(run_dir / "workflow.json")
    return load_run(run_id) or record


def _summary(record: dict[str, Any]) -> dict[str, Any]:
    keys = ("run_id", "demo", "tool", "company", "short", "problem", "decision", "contract",
            "verb", "created", "runtime_s", "data_level", "checks_passed", "all_passed")
    out = {k: record.get(k) for k in keys}
    out["checks_total"] = len(record.get("checks", []))
    out["data_source"] = record.get("data_source") or ""
    out["data_inputs"] = record.get("data_inputs") or []
    out["refused"] = record.get("refused")
    out["all_passed"] = record.get("all_passed") is True
    out["claim_scope"] = record.get("claim_scope", "legacy_unverified_method_demo")
    return out


def list_runs(limit: int = 12) -> list[dict[str, Any]]:
    root = settings().out_dir / "system"
    if not root.is_dir():
        return []
    files = sorted(root.glob("*/workflow.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    rows = []
    for path in files[:limit]:
        record = load_run(path.parent.name)
        if record is not None:
            rows.append(_summary(record))
    return rows


def load_run(run_id: str) -> dict[str, Any] | None:
    if not _safe_run_id(run_id):
        return None
    path = settings().out_dir / "system" / run_id / "workflow.json"
    if not path.is_file():
        return None
    try:
        record = parse_json(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("run_id") != run_id:
            return None
        science = record.get("science")
        integrity_failure = False
        packet_required = (record.get("claim_scope") == "method_demo_only"
                           or (path.parent / PACKET).exists())
        if science is None and packet_required and record.get("all_passed") is True:
            record["all_passed"] = False
            record["refused"] = "Missing required scientific packet"
            integrity_failure = True
        if science is not None:
            if not isinstance(science, dict) or not science.get("packet_sha256"):
                record["all_passed"] = False
                record["refused"] = "Malformed scientific packet metadata"
                integrity_failure = True
            else:
                integrity = check_packet(path.parent, science["packet_sha256"],
                                         {k: v for k, v in record.items() if k != "science"})
                manifest_hash = integrity.pop("manifest_sha256", None)
                expected_science = {"packet_sha256": science["packet_sha256"],
                                    "manifest_sha256": manifest_hash, "review_eligible": False,
                                    "blocked_checks": list(REQUIRED_CHECKS)}
                if science != expected_science:
                    integrity["failed_checks"].append("science_pointer")
                    integrity["integrity_passed"] = False
                # Bind the mutable summary view to the metrics and parameters in the packet.
                expected = {m["name"]: (m["value"], m["unit"]) for m in integrity.pop("metrics", [])}
                expected_params = integrity.pop("parameters", None)
                expected_operation = integrity.pop("operation", None)
                rows = record.get("kpis", [])
                if integrity["integrity_passed"]:
                    try:
                        current = {r["key"]: (r["value"], r["unit"]) for r in rows}
                        if (current != expected or len(current) != len(rows)
                                or record.get("parameters") != expected_params
                                or expected_operation != f'nbd.solutions.{record.get("demo")}'
                                or any(r.get("run_id") != run_id for r in rows)):
                            integrity["failed_checks"].append("workflow_summary_binding")
                            integrity["integrity_passed"] = False
                    except (KeyError, TypeError, AttributeError):
                        integrity["failed_checks"].append("workflow_summary_binding")
                        integrity["integrity_passed"] = False
                record["science_integrity"] = integrity
                if not integrity["integrity_passed"]:
                    record["all_passed"] = False
                    record["refused"] = "Scientific packet integrity check failed"
                    integrity_failure = True
        if integrity_failure:
            record.update(data_level="unverified", data_source="Integrity failure: provenance not trusted",
                          data_inputs=[], checks=[], checks_passed=0, science=None,
                          claim_scope="integrity_failed")
        if record.get("all_passed") is not True:
            # Older runs may still contain rejected values and artifact links.
            record.update(kpis=[], surface=None, table={"rows": 0, "columns": []},
                          approach=[], assumptions=[], pilot="",
                          artifacts=_artifact_urls(run_id, ["workflow.json"]),
                          all_passed=False)
        record.setdefault("claim_scope", "legacy_unverified_method_demo")
        record["operational_approved"] = False
        return record
    except (OSError, ValueError, TypeError, UnicodeError):
        return None


# --------------------------------------------------------------------- system
def health(tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    tools = catalog() if tools is None else tools
    cache = settings().cache_dir
    cache_files = len(list(cache.glob("*.json"))) if cache.is_dir() else 0
    return {
        "name": "NORA Decision System", "version": "0.1.0",
        "offline": settings().offline,
        "tools_total": len(tools),
        "tools_ready": sum(t["status"] == "connected" for t in tools),
        "layers": len(LAYERS), "workflows": len(SOLUTIONS), "sources": len(REGISTRY),
        "mcp_tools": MCP_TOOL_COUNT, "cache_files": cache_files,
        "runs": sum(1 for _ in (settings().out_dir / "system").glob("*/workflow.json")),
        "python": platform.python_version(),
        "optional": {"ortools": _has_module("ortools"), "mcp": _has_module("mcp")},
    }


def snapshot() -> dict[str, Any]:
    tools = catalog()
    arch = architecture(tools)
    runs = list_runs(12)
    latest = load_run(runs[0]["run_id"]) if runs else None
    return {
        "health": health(tools), "layers": arch["layers"], "connections": arch["connections"],
        "tools": tools, "sources": source_catalog(), "demos": demo_catalog(),
        "capabilities": [item.as_dict() for item in CAPABILITY_REGISTRY],
        "runs": runs, "latest_run": latest,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
