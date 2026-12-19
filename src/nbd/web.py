"""nbd serve: local web control plane for the NORA decision system.

Serves one self-contained console (HTML/CSS/JS from webui/) and a small JSON API:

    GET  /api/system              full snapshot: layers, tools, sources, demos, latest run
    GET  /api/health              quick health
    GET  /api/runs                recent workflow runs
    GET  /api/runs/<run_id>       one workflow run
    POST /api/run                 {"demo": "<id>" | "all"} -> gated run(s)
    POST /api/probe               run all live source probes
    GET  /api/visual/scenes       stored visual scene summaries
    GET  /api/visual/scenes/<id>  full visual manifest and claim packet
    POST /api/visual/render       {"slice": "<osm slice>"} -> visual scene
    GET  /architecture            existing offline Archify diagram
    GET  /artifacts/<run_id>/<f>  result.csv, report.json, brief.html, workflow.json
    GET  /assets/<file>           repo brand assets

Standard-library HTTP server only: no new dependency and no network call from
the page itself. Bind to 127.0.0.1 by default; use --host 0.0.0.0 for a VM.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import system
from .config import settings
from .connectors import probes
from .control import EventLog, JobLimitError, JobRunner, JobStore
from .solutions import SOLUTIONS
from .visual import ARTIFACT_NAMES, VisualStore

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
    ".gltf": "model/gltf+json; charset=utf-8",
    ".geojson": "application/geo+json; charset=utf-8",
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
        if length < 0 or length > 1_000_000:
            raise ValueError("request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("request body must be JSON")
        if not isinstance(data, dict):
            raise ValueError("request body must be a JSON object")
        return data

    def _authorized(self) -> bool:
        token = getattr(self.server, "control_token", "")
        if token:
            supplied = self.headers.get("X-NORA-Token", "")
            return hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8"))
        return not getattr(self.server, "remote_bind", False)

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

        if path == "/api/jobs":
            try:
                jobs = JobStore(settings().out_dir / "control" / "jobs.json").list(50)
            except (OSError, ValueError) as exc:
                self._error(500, str(exc))
                return
            self._json({"jobs": jobs})
            return
        m = re.fullmatch(r"/api/jobs/([A-Za-z0-9_-]+)", path)
        if m:
            try:
                job = JobStore(settings().out_dir / "control" / "jobs.json").get(m.group(1))
            except (OSError, ValueError) as exc:
                self._error(500, str(exc))
                return
            if job is None:
                self._error(404, "job not found")
            else:
                self._json(job)
            return
        if path == "/api/events":
            try:
                events = EventLog(settings().out_dir / "control" / "events.jsonl").tail(100)
            except (OSError, ValueError) as exc:
                self._error(500, str(exc))
                return
            self._json({"events": events})
            return

        if path == "/api/visual/scenes":
            try:
                scenes = VisualStore(settings().out_dir).list_scenes(50)
            except (OSError, ValueError) as exc:
                self._error(500, str(exc))
                return
            self._json({"scenes": scenes, "operational_approved": False})
            return
        m = re.fullmatch(r"/api/visual/scenes/([a-z0-9][a-z0-9._-]{0,63})/([A-Za-z0-9._-]+)", path)
        if m:
            scene_id, filename = m.group(1), m.group(2)
            if filename not in ARTIFACT_NAMES:
                self._error(404, "not found")
                return
            try:
                target = VisualStore(settings().out_dir).read_artifact(scene_id, filename)
            except (OSError, ValueError):
                target = None
            if target is None:
                self._error(404, "not found")
            else:
                self._file(target)
            return
        m = re.fullmatch(r"/api/visual/scenes/([a-z0-9][a-z0-9._-]{0,63})", path)
        if m:
            try:
                manifest = VisualStore(settings().out_dir).get(m.group(1))
            except (OSError, ValueError) as exc:
                self._error(500, str(exc))
                return
            if manifest is None:
                self._error(404, "visual scene not found")
            else:
                self._json(manifest)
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
        path = urlparse(self.path).path
        if not self._authorized():
            self._error(403, "mutation requires X-NORA-Token when the server is not bound to loopback")
            return
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._error(400, str(exc))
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
            if not RUN_LOCK.acquire(blocking=False):
                self._error(409, "another run is in progress")
                return
            try:
                runner = JobRunner()
                try:
                    job = runner.submit_and_execute("workflow_run", {"demo": demo, "params": params},
                                                   actor="web")
                except JobLimitError as exc:
                    self._error(429, str(exc))
                    return
                if job.get("status") == "failed":
                    self._error(500, str(job.get("error") or "workflow job failed"))
                    return
                summaries = job.get("result", {}).get("runs", [])
                runs = [system.load_run(item["run_id"]) or item
                        for item in summaries if isinstance(item, dict) and item.get("run_id")]
                self._json({"runs": runs, "latest": runs[-1] if runs else None, "job": job})
            except ValueError as exc:
                self._error(400, str(exc))
            finally:
                RUN_LOCK.release()
            return

        if path == "/api/probe":
            runner = JobRunner()
            try:
                job = runner.submit_and_execute("probe", {}, actor="web")
            except JobLimitError as exc:
                self._error(429, str(exc))
                return
            if job.get("status") == "failed":
                self._error(500, str(job.get("error") or "probe job failed"))
                return
            self._json({
                "results": job.get("result", {}).get("results", []),
                "when": job.get("finished") or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                "job": job,
            })
            return

        if path == "/api/visual/render":
            slice_name = payload.get("slice")
            scene_id = payload.get("scene_id")
            if not isinstance(slice_name, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", slice_name) is None:
                self._error(400, "slice must match [A-Za-z0-9_-]{1,64}")
                return
            if scene_id is not None and (not isinstance(scene_id, str)
                                         or re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", scene_id) is None):
                self._error(400, "scene_id must match [a-z0-9][a-z0-9._-]{0,63}")
                return
            osm_root = (settings().out_dir / "osm").resolve()
            osm_dir = (osm_root / slice_name).resolve()
            if osm_dir.parent != osm_root or not osm_dir.is_dir():
                self._error(404, "OSM slice not found")
                return
            if not RUN_LOCK.acquire(blocking=False):
                self._error(409, "another run is in progress")
                return
            try:
                runner = JobRunner()
                try:
                    job = runner.submit_and_execute(
                        "visual_render", {"slice": slice_name, "scene_id": scene_id}, actor="web")
                except JobLimitError as exc:
                    self._error(429, str(exc))
                    return
                except ValueError as exc:
                    self._error(400, str(exc))
                    return
                if job.get("status") == "failed":
                    self._error(500, str(job.get("error") or "visual render job failed"))
                    return
                result = job.get("result") or {}
                self._json({"job": job, "scene": result.get("scene"), "integrity": result.get("integrity")},
                           status=200 if job.get("status") == "succeeded" else 422)
            finally:
                RUN_LOCK.release()
            return

        self._error(404, "not found")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    remote_bind = False
    control_token = ""


def make_server(host: str = "127.0.0.1", port: int = 3000,
                control_token: str | None = None) -> Server:
    server = Server((host, port), Handler)
    server.remote_bind = host not in ("127.0.0.1", "localhost", "::1")
    token = os.getenv("NORA_CONTROL_TOKEN", "") if control_token is None else control_token
    server.control_token = (token or "").strip()
    return server


def serve(host: str = "127.0.0.1", port: int = 3000) -> None:
    httpd = make_server(host, port)
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    actual = httpd.server_address[1]
    print(f"NORA Decision Console  http://{shown}:{actual}", flush=True)
    print(f"Architecture diagram   http://{shown}:{actual}/architecture", flush=True)
    if httpd.remote_bind and not httpd.control_token:
        print("Remote bind: POST /api/* mutations are disabled until NORA_CONTROL_TOKEN is set.",
              flush=True)
    elif httpd.control_token:
        print("Mutations require header X-NORA-Token.", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    serve()
