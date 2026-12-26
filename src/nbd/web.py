"""nbd serve: local web control plane for the NORA decision system.

Serves one self-contained console (HTML/CSS/JS from webui/) and a small JSON API:

    GET  /api/system              full snapshot: layers, tools, sources, demos, latest run
    GET  /api/health              quick health
    GET  /api/runs                recent workflow runs
    GET  /api/runs/<run_id>       one workflow run
    GET  /api/twin/molde          OSM twin manifest+route+coastline (cache-labelled)
    GET  /api/scene/molde         scene contract: road graph+route+coast+transient
    GET  /scene                   Cesium/deck.gl/MapLibre view, offline canvas fallback
    POST requires NBD_TOKEN (Bearer/X-NBD-Token) when set; non-loopback bind without token refused
    POST /api/run                 {"demo": "<id>" | "all"} -> gated run(s)
    POST /api/probe               run all live source probes
    GET  /architecture            existing offline Archify diagram
    GET  /artifacts/<run_id>/<f>  result.csv, report.json, brief.html, workflow.json
    GET  /assets/<file>           repo brand assets

Standard-library HTTP server only: no new dependency and no network call from
the page itself. Bind to 127.0.0.1 by default; use --host 0.0.0.0 for a VM.
"""

from __future__ import annotations

import hmac
import json
import os
import mimetypes
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import scene as scene_mod
from . import system
from .config import settings
from .connectors import probes
from .solutions import SOLUTIONS

WEBUI = Path(__file__).resolve().parent / "webui"
RUN_LOCK = threading.Lock()
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/svg+xml",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "NBDControlPlane/0.1"

    # ------------------------------------------------------------ responses
    def log_message(self, fmt, *args):  # keep the console clean; real errors go to stderr by default
        return

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    def _file(self, path: Path) -> None:
        try:
            path = path.resolve()
            if not path.is_file():
                self._error(404, "not found")
                return
            body = path.read_bytes()
        except OSError:
            self._error(404, "not found")
            return
        self._send(200, body, MIME.get(path.suffix.lower(), mimetypes.guess_type(path.name)[0] or "application/octet-stream"))

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            raise ValueError("invalid Content-Length")
        if length < 0 or length > (16_000_000 if urlparse(self.path).path in ("/api/experiment","/api/jobs/submit") else 1_000_000):
            raise ValueError("request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("request body must be JSON")
        if not isinstance(data, dict):
            raise ValueError("request body must be a JSON object")
        return data

    @staticmethod
    def _within(base: Path, rel: str) -> Path | None:
        try:
            target = (base / rel).resolve()
            target.relative_to(base.resolve())
            return target
        except (ValueError, OSError):
            return None

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/api/capabilities":
            from .science.plugins import inventory
            self._json(inventory())
            return
        if path == "/api/system":
            self._json(system.snapshot())
            return
        if path == "/api/health":
            self._json(system.health())
            return

        if path == "/api/runs":
            self._json({"runs": system.list_runs(50)})
            return
        m = re.fullmatch(r"/api/runs/([A-Za-z0-9_-]+)", path)
        if m:
            run = system.load_run(m.group(1))
            if run is None:
                self._error(404, "run not found")
            else:
                self._json(run)
            return


        if path == "/api/twin/molde":
            base = settings().out_dir / "osm" / "molde"
            try:
                manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
                route = json.loads((base / "route.geojson").read_text(encoding="utf-8"))
                coast = json.loads((base / "coastline.json").read_text(encoding="utf-8"))
                summary = json.loads((base / "route.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._json({"available": False, "place": "molde",
                            "detail": "No twin artifact on disk. Build it with: nbd osm slice molde",
                            "data_level": "unverified"}, 200)
                return
            keep = {k: manifest.get(k) for k in (
                "place", "source", "source_timestamp_osm_base", "fetched_date", "licence",
                "attribution", "view_bbox_wgs84", "nodes", "edges", "ferry_edges", "graph_hash")}
            self._json({"available": True, "place": "molde", "data_level": "cache",
                        "manifest": keep, "route": route, "coastline": coast,
                        "route_summary": {k: summary.get(k) for k in
                                          ("distance_m", "duration_s", "ferry_m", "from", "to")}})
            return

        if path == "/api/scene/molde":
            self._json(scene_mod.build_scene("molde", settings().out_dir))
            return
        if path == "/scene":
            self._file(WEBUI / "scene.html")
            return
        if path == "/architecture":
            self._file(system._project_base() / "docs" / "architecture.html")
            return

        if path.startswith("/artifacts/"):
            parts = path.split("/", 3)
            if len(parts) != 4:
                self._error(404, "not found")
                return
            run_id, filename = parts[2], unquote(parts[3])
            if not RUN_ID_RE.fullmatch(run_id) or not filename or "/" in filename or "\\" in filename:
                self._error(404, "not found")
                return
            root = (settings().out_dir / "system").resolve()
            run_dir = (root / run_id).resolve()
            if run_dir.parent != root:
                self._error(404, "not found")
                return
            # Enforce the gate at the HTTP boundary, including older refused runs.
            record = system.load_run(run_id)
            if record is None:
                self._error(404, "not found")
                return
            if filename == "workflow.json":
                self._json(record)
                return
            if record.get("all_passed") is not True or f"/artifacts/{run_id}/{filename}" not in record.get("artifacts", {}).values():
                self._error(404, "not found")
                return
            target = (run_dir / filename).resolve()
            if target.parent != run_dir or not target.is_file():
                self._error(404, "not found")
                return
            self._file(target)
            return

        if path.startswith("/assets/"):
            target = self._within(system._project_base() / "assets", unquote(path[len("/assets/"):]))
            if target is None:
                self._error(404, "not found")
            else:
                self._file(target)
            return

        static = {
            "/optional_views.js": "optional_views.js",
            "/engineering_views.js": "engineering_views.js",
            "/workspaces": "workspaces.html",
            "/workspaces.js": "workspaces.js",
            **{f"/{name}_lab.js": f"{name}_lab.js"
               for name in ("winter", "safety", "solar", "install")},
            "/labs": "labs.html",
            "/labs.js": "labs.js",
            "/finance.js": "finance.js",
            "/": "index.html",
            "/index.html": "index.html",
            "/app.css": "app.css",
            "/app.js": "app.js",
        }
        if path in static:
            self._file(WEBUI / static[path])
            return
        if path in ("/favicon.ico", "/favicon.svg"):
            self._file(system._project_base() / "assets" / "mark.svg")
            return

        self._error(404, "not found")

    # --------------------------------------------------------------- POST
    def do_POST(self):
        token = os.environ.get("NBD_TOKEN", "")
        if token:
            given = self.headers.get("X-NBD-Token", "") or self.headers.get("Authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(given, token):
                self._error(401, "unauthorized: POST requires NBD_TOKEN")
                return
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._error(400, str(exc))
            return

        if path.startswith("/api/jobs/"):
            from .jobs import identity, request
            database = os.getenv("NBD_STUDY_DB")
            if not database or not Path(database).is_file():
                self._error(503, "Start the private study worker first")
                return
            try:
                actor = identity(self.headers.get("X-Study-Token", ""))
                self._json(request(database, actor, path.rsplit("/", 1)[-1], payload))
            except PermissionError:
                self._error(403, "Study access denied")
            except (ValueError, KeyError, TypeError) as exc:
                self._error(400, str(exc))
            except Exception:
                self._error(503, "Queue unavailable")
            return
        if path == "/api/winter-inputs":
            from .connectors.molde_lab import snapshot
            try:
                self._json(snapshot(payload))
            except (ValueError, OSError, KeyError) as exc:
                self._error(400, str(exc))
            except Exception as exc:
                self._error(503, type(exc).__name__ + " while preparing sources")
            return
        if path == "/api/experiment":
            from .science.experiments import execute
            from .science import canonical_json
            try:
                with RUN_LOCK:
                    packet = execute(payload.get("model"), payload.get("params"), payload.get("parent"))
                    encoded = canonical_json(packet).encode("utf-8")
                self._send(200, encoded, "application/json; charset=utf-8")
            except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
                self._error(400, str(exc))
            except ImportError:
                self._error(503, "Optional workspace unavailable. Use the workflow in /labs.")
            except Exception as exc:
                self._error(500, type(exc).__name__ + " during experimental run")
            return

        if path == "/api/labs":
            import csv
            from time import perf_counter
            from .science.experiments import manifest, plain
            started = perf_counter()
            from .engines.storm import storm
            from .solutions.fusen_install import simulate_installation
            demo = payload.get("demo")
            params = payload.get("params", {})
            supplied = dict(params) if isinstance(params, dict) else {}
            try:
                if not isinstance(params, dict):
                    raise ValueError("Expected named parameters")
                with RUN_LOCK:
                    if demo == "storm":
                        result = storm(**params)
                    elif demo == "hoist":
                        count = params.pop("panels")
                        minutes = params.pop("minutes")
                        if type(count) is not int or not 1 <= count <= 500:
                            raise ValueError("Use 1 to 500 panels")
                        events = simulate_installation([minutes] * count, **params)
                        result = {"rows": events.to_dict("records")}
                    elif demo in ("fusen", "fusen_install", "vegvesen", "vegvesen_winter"):
                        if {"osm_graph_path", "osm_manifest_path"} & params.keys():
                            raise ValueError("Use the configured road graph")
                        run = system.run_workflow(demo, params=params)
                        result = {"run": run, "rows": []}
                        if run["all_passed"] and "result_csv" in run["artifacts"]:
                            path_csv = settings().out_dir / "system" / run["run_id"] / "result.csv"
                            with path_csv.open(encoding="utf-8", newline="") as stream:
                                result["rows"] = list(csv.DictReader(stream))
                            if payload.get("extended") is True:
                                from .engines.scenarios import portfolio, sizing
                                effective = run["parameters"]
                                if demo == "vegvesen":
                                    result["simulation"] = portfolio(
                                        result["rows"], effective["measure_effect"],
                                        effective["effect_spread"], effective["seed"])
                                elif demo == "fusen":
                                    result["sizing"] = sizing(result["rows"], effective)
                    else:
                        raise ValueError("Unknown lab")
                result = plain(result)
                meta = manifest(demo, supplied, result, perf_counter()-started)
                meta["scope"] = "Legacy lab. Inputs are overrides only. See workflow provenance for sources."
                meta["extended"] = payload.get("extended") is True
                self._json({**result, "research_metadata": meta})
            except (TypeError, ValueError, KeyError) as exc:
                self._error(400, str(exc))
            except Exception as exc:
                self._error(500, str(exc))
            return

        if path == "/api/run":
            demo = str(payload.get("demo") or "")
            if demo == "all":
                targets = list(SOLUTIONS)
            elif demo in SOLUTIONS:
                targets = [demo]
            else:
                self._error(400, f"unknown demo {demo!r}; choose from {', '.join(SOLUTIONS)} or 'all'")
                return
            params = payload.get("params")
            if params is not None and (not isinstance(params, dict) or demo == "all"):
                self._error(400, "params must be an object for one workflow")
                return
            try:
                with RUN_LOCK:
                    runs = [system.run_workflow(name, params=params) for name in targets]
            except Exception as exc:  # solver/runtime error: report it, do not leave a partial report
                self._error(500, f"{type(exc).__name__}: {exc}")
                return
            self._json({"runs": runs, "latest": runs[-1]})
            return

        if path == "/api/probe":
            try:
                results = probes.run_all()
            except Exception as exc:
                self._error(500, f"{type(exc).__name__}: {exc}")
                return
            self._json({
                "results": results,
                "when": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            })
            return

        self._error(404, "not found")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(host: str = "127.0.0.1", port: int = 3000) -> Server:
    if host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("NBD_TOKEN"):
        raise ValueError("refusing non-loopback bind without NBD_TOKEN set")
    return Server((host, port), Handler)


def serve(host: str = "127.0.0.1", port: int = 3000) -> None:
    httpd = make_server(host, port)
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    actual = httpd.server_address[1]
    print(f"NORA Decision Console  http://{shown}:{actual}", flush=True)
    print(f"Architecture diagram   http://{shown}:{actual}/architecture", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    serve()

