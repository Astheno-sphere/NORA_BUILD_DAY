"""Offline adversarial checks for the actual public-data adapter and MCP registration."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from nbd.capabilities import (ConnectorClient, ConnectorError, HTTPResponse,
                              REGISTRY, capability_health, get_capability, search_capabilities)
from nbd.capabilities.connectors import MAX_BYTES, _bounded_get


def response(body: dict | bytes, status=200, headers=None):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    return HTTPResponse(status, headers if headers is not None else {
        "Content-Type": "application/json", "Cache-Control": "max-age=600",
    }, body)


def tool_result_is_error(result):
    """MCP 2 uses snake_case; MCP 1 uses the protocol's camelCase name."""
    if hasattr(result, "is_error"):
        return result.is_error
    return result.isError


def forecast():
    return {
        "type": "Feature", "geometry": {"type": "Point", "coordinates": [7.16, 62.74, 10]},
        "properties": {"meta": {"units": {"air_temperature": "celsius"}},
                       "timeseries": [
                           {"time": "2026-12-18T13:00:00Z", "data": {"instant": {"details": {"air_temperature": -2.5}}}},
                           {"time": "2026-12-18T14:00:00Z", "data": {"instant": {"details": {"air_temperature": -2.0}}}},
                       ]},
    }


class CapabilityTests(unittest.TestCase):
    def test_catalogue_is_not_executable_tool_count(self):
        self.assertGreater(len(REGISTRY), 20)
        self.assertEqual(len(REGISTRY), len({item.id for item in REGISTRY}))
        self.assertEqual({item.id for item in search_capabilities(executable_only=True)},
                         {"met.locationforecast", "nvdb.road_objects", "crossref.works"})
        self.assertEqual(search_capabilities("road weather")[0].id, "met.locationforecast")
        self.assertFalse(get_capability("ampl").executable)
        self.assertEqual(capability_health("ampl")["network_health"], "not_probed")
        with self.assertRaises(ValueError):
            get_capability("https://arbitrary.example")
        with self.assertRaises(ValueError):
            search_capabilities(limit=100)

    def test_live_opt_in_and_offline_override(self):
        with patch.dict(os.environ, {"NORA_ALLOW_LIVE_CONNECTORS": "1", "NBD_OFFLINE": "1"}):
            with self.assertRaises(ConnectorError) as exc:
                ConnectorClient.from_env().crossref_search("transport")
            self.assertEqual(exc.exception.code, "live_disabled")
        with self.assertRaises(ConnectorError) as exc:
            ConnectorClient().met_forecast(62.74, 7.16)
        self.assertEqual(exc.exception.code, "live_disabled")
        with patch.dict(os.environ, {"NBD_OFFLINE": ""}):
            with self.assertRaises(ConnectorError) as exc:
                ConnectorClient(allow_live=True).met_forecast(62.74, 7.16)
            self.assertEqual(exc.exception.code, "contact_required")
        with self.assertRaises(ConnectorError) as exc:
            _bounded_get("https://api.met.no.evil.example/path", {})
        self.assertEqual(exc.exception.code, "blocked_origin")
        with self.assertRaises(ValueError):
            ConnectorClient(contact="https://test.example\r\nHeader: x")

    def test_met_fixed_origin_cache_and_wire_hash(self):
        calls = []
        raw = response(forecast(), headers={"Content-Type": "application/geo+json",
                                            "Cache-Control": "max-age=600"})
        def fixture(url, headers):
            calls.append((url, headers))
            return raw
        client = ConnectorClient(contact="https://research.example", transport=fixture)
        first = client.met_forecast(62.740001, 7.160002, rows=1)
        second = client.met_forecast(62.74, 7.16, rows=2)
        self.assertEqual(len(calls), 1)
        self.assertEqual(urlsplit(calls[0][0]).hostname, "api.met.no")
        self.assertEqual(parse_qs(urlsplit(calls[0][0]).query), {"lat": ["62.7400"], "lon": ["7.1600"]})
        self.assertIn("https://research.example", calls[0][1]["User-Agent"])
        self.assertEqual(first["source"]["body_sha256"], hashlib.sha256(raw.body).hexdigest())
        self.assertEqual(first["source"]["mode"], "injected")
        self.assertEqual(second["source"]["delivery"], "cache")
        self.assertEqual(len(first["data"]["timeseries"]), 1)
        self.assertEqual(len(second["data"]["timeseries"]), 2)
        self.assertEqual(first["data"]["total_available_rows"], 2)
        self.assertFalse(first["scientifically_validated"])
        self.assertEqual(client.health("met.locationforecast")["last_request"]["mode"], "injected")
        self.assertFalse(client.health("met.locationforecast")["live_enabled"])

    def test_revalidation_and_freshness(self):
        calls=[]
        raw = response(forecast(), headers={"Content-Type": "application/json",
                                            "Cache-Control": "max-age=0", "ETag": "v1"})
        def fixture(url, headers):
            calls.append(headers)
            if len(calls) == 1:
                return raw
            return response(b"", status=304, headers={"Cache-Control": "max-age=600"})
        client = ConnectorClient(transport=fixture)
        first = client.met_forecast(62.74, 7.16)
        second = client.met_forecast(62.74, 7.16)
        self.assertEqual(calls[1]["If-None-Match"], "v1")
        self.assertEqual(first["source"]["body_sha256"], second["source"]["body_sha256"])
        self.assertEqual(second["source"]["delivery"], "revalidated_cache")

    def test_schema_refusal_and_no_fabricated_success(self):
        invalid = forecast()
        invalid["properties"]["timeseries"][0]["data"]["instant"]["details"]["air_temperature"] = "cold"
        client = ConnectorClient(transport=lambda *_: response(invalid))
        with self.assertRaises(ConnectorError) as exc:
            client.met_forecast(62.74, 7.16)
        self.assertEqual(exc.exception.code, "schema_drift")
        self.assertEqual(client.health("met.locationforecast")["last_request"]["status"], "failed")
        for payload in [b'{"a":1, "a":2}', b'{"a":NaN}', b'{"a":1e999}', b'{"a":"\\ud800"}', b"x" * (MAX_BYTES + 1)]:
            client = ConnectorClient(transport=lambda *_: response(payload))
            with self.assertRaises(ConnectorError):
                client.met_forecast(62.74, 7.16)
            self.assertEqual(client.health("met.locationforecast")["last_request"]["status"], "failed")
        client = ConnectorClient(transport=lambda *_: response(b"", 429))
        with self.assertRaises(ConnectorError) as exc:
            client.met_forecast(62.74, 7.16)
        self.assertEqual(exc.exception.code, "http_error")

    def test_met_missing_units_values_duplicate_time_and_runtime_offline(self):
        for case in ("missing", "units", "duplicate", "unordered"):
            invalid = forecast()
            series = invalid["properties"]["timeseries"]
            if case == "missing":
                series[0]["data"]["instant"]["details"].pop("air_temperature")
            elif case == "units":
                invalid["properties"]["meta"]["units"] = {}
            elif case == "duplicate":
                series[1]["time"] = series[0]["time"]
            else:
                series.reverse()
            client = ConnectorClient(transport=lambda *_: response(invalid))
            with self.subTest(case=case), self.assertRaises(ConnectorError) as exc:
                client.met_forecast(62.74, 7.16)
            self.assertEqual(exc.exception.code, "schema_drift")
        with patch.dict(os.environ, {"NBD_OFFLINE": "", "NORA_ALLOW_LIVE_CONNECTORS": "1"}):
            client = ConnectorClient(allow_live=True, contact="https://research.example")
            self.assertTrue(client.health("met.locationforecast")["live_enabled"])
            with patch.dict(os.environ, {"NBD_OFFLINE": "1"}):
                self.assertFalse(client.health("met.locationforecast")["live_enabled"])
                with self.assertRaises(ConnectorError) as exc:
                    client.met_forecast(62.74, 7.16)
                self.assertEqual(exc.exception.code, "live_disabled")

    def test_mcp_context_budget_is_explicit(self):
        from nbd.capabilities.mcp_server import _compact_for_agent
        result = {"data": {"large": "x" * (48 * 1024)}, "source": {"body_sha256": "abc"}}
        compact = _compact_for_agent(result)
        self.assertIsNone(compact["data"])
        self.assertIn("reason", compact["data_omitted"])
        self.assertEqual(compact["source"]["body_sha256"], "abc")
        self.assertIsNotNone(result["data"])

    def test_invalid_parameters_do_not_invoke_transport(self):
        def forbidden(*args):
            self.fail("Invalid request invoked transport")
        client = ConnectorClient(transport=forbidden)
        for latitude, longitude in [(math.nan, 10), (90.1, 0), (0, math.inf), (True, 5)]:
            with self.assertRaises(ValueError):
                client.met_forecast(latitude, longitude)
        with self.assertRaises(ValueError):
            client.nvdb_road_objects("1/../../", 1506)
        with self.assertRaises(ValueError):
            client.crossref_search("x", rows=1000)

    def test_nvdb_limits_identification_and_no_pagination(self):
        calls = []
        def fixture(url, headers):
            calls.append((url, headers))
            return response({"objekter": [{"id": 112}], "metadata": {"neste": {"href": "https://evil.example/"}}})
        client = ConnectorClient(transport=fixture)
        result = client.nvdb_road_objects(60, 1506, rows=1)
        self.assertEqual(len(calls), 1)
        self.assertTrue(urlsplit(calls[0][0]).path.endswith("/vegobjekter/60"))
        self.assertEqual(parse_qs(urlsplit(calls[0][0]).query)["antall"], ["1"])
        self.assertEqual(calls[0][1]["X-Client"], "NORA_BUILD_DAY")
        self.assertIn("incomplete page", result["scope"])
        self.assertEqual(result["source"]["mode"], "injected")
        bad = ConnectorClient(transport=lambda *_: response({"objekter": [{"id": 1}, {"id": 2}], "metadata": {}}))
        with self.assertRaises(ConnectorError):
            bad.nvdb_road_objects(60, 1506, rows=1)

    def test_crossref_fixed_origin_and_contact_not_in_source(self):
        calls = []
        def fixture(url, headers):
            calls.append((url, headers))
            return response({"status": "ok", "message": {"items": [{"DOI": "10.1234/example", "title": ["Example"]}]}})
        client = ConnectorClient(transport=fixture, contact="research@example.org")
        result = client.crossref_search("transport & snow", rows=1)
        self.assertEqual(urlsplit(calls[0][0]).hostname, "api.crossref.org")
        self.assertEqual(parse_qs(urlsplit(calls[0][0]).query)["query"], ["transport & snow"])
        self.assertNotIn("research@example.org", result["source"]["url"])
        self.assertFalse(result["scientifically_validated"])
        self.assertEqual(result["source"]["mode"], "injected")

    def test_tool_result_error_flag_sdk_compatibility(self):
        for flag in (False, True):
            self.assertIs(tool_result_is_error(SimpleNamespace(is_error=flag)), flag)
            self.assertIs(tool_result_is_error(SimpleNamespace(isError=flag)), flag)
        with self.assertRaises(AttributeError):
            tool_result_is_error(SimpleNamespace())

    @unittest.skipUnless(importlib.util.find_spec("mcp") is not None, "MCP SDK extra not installed")
    def test_actual_sdk_stdio_registration(self):
        # Exercise actual MCP transport in a child process, with outbound traffic
        # explicitly disabled; isolated from optional company/solver dependencies.
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        pythonpath = str(Path(__file__).resolve().parents[1] / "src")
        program = ("try:\n from mcp.server.mcpserver import MCPServer as Server\n"
                   "except ImportError:\n from mcp.server.fastmcp import FastMCP as Server\n"
                   "from nbd.capabilities.mcp_server import register_tools\n"
                   "s=Server('registry-test'); register_tools(s); s.run(transport='stdio')")
        env = dict(os.environ, NBD_OFFLINE="1", NORA_ALLOW_LIVE_CONNECTORS="0", PYTHONPATH=pythonpath)
        params = StdioServerParameters(command=sys.executable, args=["-c", program], env=env)

        async def handshake():
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    self.assertEqual({tool.name for tool in listed.tools},
                                     {"discover_capabilities", "capability_health", "fetch_met_forecast",
                                      "fetch_nvdb_road_objects", "search_crossref_publications"})
                    result = await session.call_tool("discover_capabilities", {"query": "weather", "limit": 2})
                    self.assertIs(tool_result_is_error(result), False)
                    self.assertIn("met.locationforecast", str(result.model_dump()))
                    refused = await session.call_tool("fetch_met_forecast", {"latitude": 62.74, "longitude": 7.16})
                    self.assertIs(tool_result_is_error(refused), True)
        asyncio.run(asyncio.wait_for(handshake(), timeout=20))


if __name__ == "__main__":
    unittest.main()
