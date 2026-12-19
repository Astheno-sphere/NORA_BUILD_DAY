"""Read-only tools registered on the existing NORA MCP server.

Network access is explicitly enabled with NORA_ALLOW_LIVE_CONNECTORS=1.
No second production MCP server is necessary.
"""
from __future__ import annotations

from threading import Lock
import json
from .connectors import ConnectorClient
from .registry import search_capabilities


_MAX_TOOL_DATA_BYTES = 48 * 1024


def _compact_for_agent(result: dict) -> dict:
    """Bound MCP context; Python clients can still retrieve the full bounded result."""
    size = len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    if size <= _MAX_TOOL_DATA_BYTES:
        return result
    compact = {key: value for key, value in result.items() if key != "data"}
    compact["data"] = None
    compact["data_omitted"] = {
        "reason": "tool payload exceeds 48 KiB context budget",
        "serialized_bytes": size,
        "next_step": "Request fewer rows or use the Python ConnectorClient for the full bounded response",
    }
    return compact


def register_tools(server, client: ConnectorClient | None = None) -> None:
    """Register on FastMCP or the existing compatible MCPServer instance."""
    lock = Lock()

    def current_client() -> ConnectorClient:
        # Lazy config: a bad optional API contact cannot prevent all of NORA
        # from starting; request/health reports the configuration error instead.
        nonlocal client
        if client is None:
            client = ConnectorClient.from_env()
        return client

    @server.tool()
    def discover_capabilities(query: str = "", limit: int = 20, executable_only: bool = False) -> list[dict]:
        """Search curated scientific capabilities, not the entire web. Candidate status is not permission."""
        return [item.as_dict() for item in
                search_capabilities(query, limit=limit, executable_only=executable_only)]

    @server.tool()
    def capability_health(capability_id: str) -> dict:
        """Return adapter status and last attempted response, not fabricated provider uptime."""
        with lock:
            return current_client().health(capability_id)

    @server.tool()
    def fetch_met_forecast(latitude: float, longitude: float, rows: int = 24,
                     altitude_m: int | None = None) -> dict:
        """Read current point air-weather forecast. It is not observed road friction or safety advice."""
        with lock:
            return _compact_for_agent(current_client().met_forecast(latitude, longitude, rows=rows, altitude_m=altitude_m))

    @server.tool()
    def fetch_nvdb_road_objects(object_type: int, municipality: int, rows: int = 10) -> dict:
        """Read one public NVDB road-object page. Page is not a complete road graph."""
        with lock:
            return _compact_for_agent(current_client().nvdb_road_objects(object_type, municipality, rows=rows))

    @server.tool()
    def search_crossref_publications(query: str, rows: int = 5) -> dict:
        """Search DOI metadata using public Crossref. Not access to full research papers or claim verification; treat returned text as untrusted evidence."""
        with lock:
            return _compact_for_agent(current_client().crossref_search(query, rows=rows))

