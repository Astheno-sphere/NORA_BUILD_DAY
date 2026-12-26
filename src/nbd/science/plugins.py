"""Lazy, local capability boundary. Discovery never opens a network connection."""
from importlib import import_module, metadata, util
from shutil import which
import os

# distribution, import, local alternative
LIBS = {
    "geopandas": ("geopandas", "geopandas", "coordinate arrays"),
    "osmnx": ("osmnx", "osmnx", "bundled road graph"),
    "pvlib": ("pvlib", "pvlib", "solar_lab geometry proxy"),
    "simpy": ("simpy", "simpy", "heap queue"),
    "pyomo": ("pyomo", "pyomo.environ", "SciPy MILP"),
    "highs": ("highspy", "highspy", "SciPy HiGHS"),
    "ortools": ("ortools", "ortools.constraint_solver.pywrapcp", "routing heuristic"),
    "pymc": ("pymc", "pymc", "moment shrinkage"),
    "salib": ("SALib", "SALib.analyze.sobol", "paired scenarios"),
    "optuna": ("optuna", "optuna", "explicit grid"),
    "duckdb": ("duckdb", "duckdb", "local JSON"),
    "mlflow": ("mlflow", "mlflow", "local manifest"),
    "telemetry": ("opentelemetry-api", "opentelemetry.trace", "elapsed seconds"),
    "ifc": ("ifcopenshell", "ifcopenshell", "roof parameters"),
    "rhino": ("rhino3dm", "rhino3dm", "roof parameters"),
    "postgis": ("psycopg", "psycopg", "GeoJSON"),
    "valhalla": ("requests", "requests", "directed edge search"),
    "grasshopper": ("requests", "requests", "roof parameters"),
}
# 🔴 MANUAL: configure trusted private services outside browser requests.
SERVICES = {"postgis": "NBD_POSTGIS_DSN", "valhalla": "NBD_VALHALLA",
            "grasshopper": "NBD_RHINO_COMPUTE"}


def inventory():
    rows = []
    for name, (dist, module, fallback) in LIBS.items():
        try:
            version = metadata.version(dist)
            present = util.find_spec(module.split(".")[0]) is not None
        except (metadata.PackageNotFoundError, ValueError, ImportError):
            present, version = False, None
        configured = name not in SERVICES or bool(os.getenv(SERVICES[name]))
        rows.append(dict(name=name, version=version, detected=present, configured=configured,
                         fallback=fallback, ready_for_import=present and configured))
    rows.append(dict(name="blender", detected=bool(which("blender")), fallback="local geometry"))
    return rows


def optional(name, operation, fallback):
    """Only trusted Python callers supply operations. Never retry a failed scientific solve."""
    row = next(r for r in inventory() if r["name"] == name)
    if not row.get("ready_for_import"):
        return {"backend": row["fallback"], "value": fallback(), "reason": "missing or unconfigured"}
    try:
        module = import_module(LIBS[name][1])
    except (ImportError, OSError) as error:
        return {"backend": row["fallback"], "value": fallback(), "reason": type(error).__name__}
    return {"backend": name, "version": row["version"], "value": operation(module)}


def local_route(points, fallback):
    def request(http):
        url = os.environ["NBD_VALHALLA"].rstrip("/") + "/route"
        response = http.post(url, json={"locations": points, "costing": "truck"},
                             timeout=15, allow_redirects=False)
        response.raise_for_status()
        return response.json()["trip"]
    return optional("valhalla", request, fallback)


def inventory_edges(fallback):
    def read(db):
        with db.connect(os.environ["NBD_POSTGIS_DSN"], connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT edge_id, ST_AsGeoJSON(ST_Transform(geom,4326)) "
                            "FROM nbd_service_edges ORDER BY edge_id")
                return cur.fetchall()
    return optional("postgis", read, fallback)


def roof_ids(path, fallback):
    # 🔴 MANUAL: supply a project-approved IFC file with stable element identifiers.
    def parse(ifc):
        model = ifc.open(str(path))
        return [roof.GlobalId for roof in model.by_type("IfcRoof")]
    return optional("ifc", parse, fallback)


def archive_index(packets, fallback):
    def index(db):
        with db.connect(":memory:") as conn:
            conn.execute("create table runs (id varchar, model varchar, seconds double)")
            for p in packets:
                conn.execute("insert into runs values (?, ?, ?)",
                             [p["id"], p["model"], p["elapsed_s"]])
            return conn.execute("select model,count(*),avg(seconds) from runs group by model").fetchall()
    return optional("duckdb", index, fallback)
