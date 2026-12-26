"""Opt-in local research adapters. No automatic uploads or remote execution."""
from pathlib import Path
import json
import os
import shutil
import subprocess

import numpy as np

from .plugins import optional


def hierarchical_counts(design, exposure, observed, region, seed, fallback):
    """Train on historical rows only. Diagnose chains before interpreting posterior draws."""
    def fit(pm):
        _, groups = np.unique(region, return_inverse=True)
        with pm.Model():
            beta = pm.Normal("beta", 0, 2, shape=design.shape[1])
            scale = pm.HalfNormal("scale", 1)
            z = pm.Normal("z", 0, 1, shape=int(groups.max()) + 1)
            log_mu = pm.math.dot(design, beta) + scale * z[groups]
            mu = pm.Deterministic("mu", exposure * pm.math.exp(log_mu))
            alpha = pm.HalfNormal("dispersion", 5)
            pm.NegativeBinomial("count", mu=mu, alpha=alpha, observed=observed)
            return pm.sample(draws=1000, tune=1000, chains=4, random_seed=seed, cores=1)
    return optional("pymc", fit, fallback)


def sobol(bounds, objective, seed, fallback):
    def analyse(module):
        from SALib.sample.sobol import sample
        problem = dict(num_vars=len(bounds), names=list(bounds), bounds=list(bounds.values()))
        points = sample(problem, 256, calc_second_order=False, seed=seed)
        values = np.asarray([objective(dict(zip(bounds, x))) for x in points])
        if not np.isfinite(values).all() or np.ptp(values) == 0:
            raise ValueError("Sensitivity requires varying finite outcomes")
        return module.analyze(problem, values, calc_second_order=False, seed=seed)
    return optional("salib", analyse, fallback)


def study(bounds, objective, seed, trials, fallback):
    def optimise(optuna):
        sampler = optuna.samplers.TPESampler(seed=seed)
        research = optuna.create_study(direction="maximize", sampler=sampler)
        research.optimize(lambda t: objective({k: t.suggest_float(k, *v) for k,v in bounds.items()}),
                          n_trials=trials, n_jobs=1)
        return research.trials_dataframe()
    return optional("optuna", optimise, fallback)


def irradiance(index, weather, params, fallback):
    def project(pv):
        site = pv.location.Location(params["latitude"], params["longitude"],
                                    altitude=params["elevation_m"])
        sun = site.get_solarposition(index)
        return pv.irradiance.get_total_irradiance(
            params["tilt"], params["azimuth"], sun.apparent_zenith, sun.azimuth,
            weather["dni"], weather["ghi"], weather["dhi"])["poa_global"]
    return optional("pvlib", project, fallback)


def hoist_queue(requests, duration, fallback):
    """Independent fixed-arrival replay for the shared lift."""
    def replay(simpy):
        env = simpy.Environment()
        lift = simpy.Resource(env, capacity=1)
        waits = {}
        def job(index, t):
            yield env.timeout(t)
            with lift.request() as req:
                yield req
                waits[index] = env.now - t
                yield env.timeout(duration)
        for index, t in enumerate(requests):
            env.process(job(index, t))
        env.run()
        return waits
    return optional("simpy", replay, fallback)


def portfolio_model(benefits, costs, budget, fallback):
    """Alternative algebraic formulation for independent solver comparison."""
    def build(pyo):
        m = pyo.ConcreteModel()
        m.items = pyo.Set(initialize=list(range(len(costs))))
        m.choose = pyo.Var(m.items, domain=pyo.Binary)
        m.cost = pyo.Constraint(expr=sum(costs[i]*m.choose[i] for i in m.items) <= budget)
        m.benefit = pyo.Objective(expr=sum(benefits[i]*m.choose[i] for i in m.items),
                                  sense=pyo.maximize)
        return m
    return optional("pyomo", build, fallback)


def export_run(record, fallback):
    # 🔴 MANUAL: call only with an approved MLflow tracking destination. No CSV uploads.
    def track(mlflow):
        with mlflow.start_run(run_name=record["id"]) as run:
            mlflow.set_tags({k: record[k] for k in ("model","version","input_digest","classification")})
            mlflow.log_metric("elapsed_s", record["elapsed_s"])
            return run.info.run_id
    return optional("mlflow", track, fallback)


def trace(name, operation, fallback):
    def invoke(api):
        with api.get_tracer("nbd.research").start_as_current_span(name):
            return operation()
    return optional("telemetry", invoke, fallback)


def project_edges(geojson, crs, fallback):
    return optional("geopandas", lambda gp: gp.GeoDataFrame.from_features(
        geojson["features"], crs="EPSG:4326").to_crs(crs), fallback)


def graphml(path, fallback):
    return optional("osmnx", lambda ox: ox.load_graphml(filepath=path), fallback)


def cad_mesh(vertices, faces, path, fallback):
    def write(rhino):
        model = rhino.File3dm()
        mesh = rhino.Mesh()
        for point in vertices:
            mesh.Vertices.Add(*point)
        for face in faces:
            mesh.Faces.AddFace(*face)
        model.Objects.AddMesh(mesh)
        if not model.Write(str(path), 7):
            raise OSError("Failed to write 3DM")
        return str(path)
    return optional("rhino", write, fallback)


def blender_mesh(obj, destination, fallback):
    # Local file conversion only. Do not execute embedded project scripts.
    executable = shutil.which("blender")
    if not executable:
        return {"backend": "OBJ", "value": fallback()}
    code = ("import bpy,sys; bpy.ops.wm.read_factory_settings(use_empty=True); "
            "bpy.ops.wm.obj_import(filepath=sys.argv[-2]); "
            "bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])")
    subprocess.run([executable, "--background", "--factory-startup", "--disable-autoexec",
                    "--python-exit-code", "1", "--python-expr", code, "--",
                    str(Path(obj).resolve()), str(Path(destination).resolve())],
                   check=True, timeout=120)
    return {"backend":"blender", "value":str(destination)}


def grasshopper(definition, values, fallback):
    # 🔴 MANUAL: licence Rhino Compute, authorise the endpoint and approve the definition.
    def evaluate(http):
        import base64
        url = os.environ["NBD_RHINO_COMPUTE"].rstrip("/") + "/grasshopper"
        key = os.getenv("NBD_COMPUTE_KEY")
        headers = {"RhinoComputeKey":key} if key else {}
        payload = {"algo":base64.b64encode(Path(definition).read_bytes()).decode(), "values":values}
        response = http.post(url, json=payload, headers=headers, allow_redirects=False, timeout=90)
        response.raise_for_status()
        return response.json()
    return optional("grasshopper", evaluate, fallback)
