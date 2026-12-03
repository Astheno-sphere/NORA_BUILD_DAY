"""MCP server: lets Claude (Desktop / Code) call the connectors and solvers as tools.

Run:  nbd-mcp            (stdio)
Works with the MCP Python SDK 1.x (FastMCP) and 2.x (MCPServer).
"""

from __future__ import annotations

import json

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

import numpy as np

from .connectors import REGISTRY, live
from .engines.optimise import battery_dispatch, knapsack_select, speed_plan
from .solutions import SOLUTIONS

mcp = _Server(
    "nora-build-day",
    instructions=(
        "Tools for the NORA Problem-Solving Day (16 Dec 2026). Each company has a solve_<company> tool "
        "that returns KPIs before/after, the three-layer approach and a proposed pilot. Data tools fall back "
        "to cache or synthetic data and say which in 'data_source'."
    ),
)


def _df(df, src, n: int = 200) -> str:
    return json.dumps({"source": src, "rows": len(df), "head": json.loads(df.head(n).to_json(orient="records", date_format="iso"))})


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


# ----------------------------------------------------------------- solver tools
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
        return json.dumps(fn().summary(), ensure_ascii=False, default=float)
    tool.__name__ = f"solve_{name}"
    tool.__doc__ = f"Run the {name} demo end to end. {(fn.__module__ and __import__(fn.__module__, fromlist=['x']).__doc__ or '').strip().splitlines()[0]}"
    mcp.tool()(tool)


for _n, _fn in SOLUTIONS.items():
    _register(_n, _fn)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
