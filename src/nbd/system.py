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
from .provenance import input_label, overall_level, parse_data_source, real_input_count
from .report import GATES, Refused, Report, brief_html
from .solutions import SOLUTIONS

MCP_TOOL_COUNT = 30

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
     "description": "LP and MILP dispatch, routing, regret ladders, split-half verdicts and break-even surfaces."},
    {"id": "L5", "key": "gates", "name": "Gates", "verb": "Verify",
     "tagline": "Report or refuse",
     "description": "G0 card, G1 baseline, G2 feasibility, G3 evaluation, G4 provenance, G5 offline and G6 straddle."},
    {"id": "L6", "key": "deliver", "name": "Deliver", "verb": "Decide",
     "tagline": "Brief, MCP, CLI, web",
     "description": "Nine decision workflows behind one runner, an offline brief per run, a 30-tool MCP server, the CLI and this console."},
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
    "fusen": {"company": "Solenergi FUSen", "short": "FUSen", "contract": "fusen-sizing-01",
              "verb": "CHOOSE", "objective": "maximise battery value next to rooftop PV", "direction": "max"},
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
              "kpi": "saving_nok_per_year_est", "kpi_unit": "NOK/yr",
              "label": "Battery size vs estimated annual saving"},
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
    if k.endswith("_per_asset_month"):
        return "events / asset-month"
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
          code: str, *, status: str = "connected", note: str = "", **extra: Any) -> dict[str, Any]:
    out = {"id": tool_id, "name": name, "layer": layer, "kind": kind,
           "description": description, "code": code, "status": status,
           "note": note}
    out.update(extra)
    return out
