"""nbd: command line for the NORA Build Day toolkit.

    nbd demo all | nbd demo glitre_choices vegvesen_winter
    nbd companies [key] [--enrich]
    nbd sources | nbd probe [--md FILE] | nbd prefetch
    nbd pull-data          download the data release built by the fetch-data workflow into .cache/
    nbd system [--json]    connected layers, tools and sources
    nbd workflow [names]   run gated workflows and write out/system/<run_id>/
    nbd contracts          data contracts, Parquet snapshots and drift alerts
    nbd backtest           last-winter regret and calibration evals (CI gate)
    nbd decision list|record|outcome   decision ledger and measured regret
    nbd capabilities [query]           search the curated capability registry
    nbd verify-run RUN_ID              recheck stored scientific packet hashes
    nbd workers [ID]                   worker and runtime manifests with promotion stage
    nbd jobs list|show|run             bounded control-plane job records and execution
    nbd raven RUN_ID                   scientific critique of one stored run
    nbd visual render|list|verify       render deterministic scenes and recheck their packets
    nbd osm fetch|slice    cached real OSM Molde extract, graph, route, state and SVG plates
    nbd serve              open the local control plane on http://127.0.0.1:3000
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from . import companies as co
from .config import settings
from .connectors import REGISTRY, live
from .solutions import COMPANY_OF, SOLUTIONS

REPO = "Astheno-sphere/NORA_BUILD_DAY"
DATA_TAG = "data-latest"
DATA_ASSET = "nbd-cache.tar.gz"

# Exact connector calls the workflows make. Prefetching these windows means an offline
# run finds live/cached data instead of falling back, even when the default window differs.
WORKFLOW_WARM = (
    ("fusen:pv", lambda: live.pv_production(59.91, 10.75, 400.0, start="2023-06-01", days=14)),
    ("fusen:prices", lambda: live.spot_prices("2026-06-01", 14)),
    ("glitre:temperature", lambda: live.temperature("drammen", "2026-10-20", 42)),
    ("glitre:prices", lambda: live.spot_prices("2026-10-20", 42)),
    ("glitre_choices:temperature", lambda: live.temperature("drammen", "2026-01-12", 7)),
    ("glitre_choices:prices", lambda: live.spot_prices("2026-01-12", 7)),
    ("vegvesen:accidents", lambda: live.nvdb_objects("trafikkulykke", 1506, 500)),
    ("vegvesen:traffic", lambda: live.nvdb_objects("trafikkmengde", 1506, 500)),
    ("vegvesen_winter:traffic_points", lambda: live.traffic_points(15)),
    ("statsbygg:prices", lambda: live.spot_prices("2026-12-01", 14)),
    ("grieg:ais", lambda: live.barentswatch_ais()),
)


def cmd_demo(names: list[str]) -> int:
    targets = list(SOLUTIONS) if names in ([], ["all"]) else names
    out = settings().out_dir
    for n in targets:
        if n not in SOLUTIONS:
            print(f"unknown solution {n}; choose from {', '.join(SOLUTIONS)}")
            return 2
        r = SOLUTIONS[n]()
        r.save(out)
        print(r.to_text(), end="\n\n")
    print(f"results written to {out}/")
    return 0


def cmd_companies(key: str | None, enrich: bool) -> int:
    if enrich:
        for k, s in co.enrich().items():
            print(f"{k:10s} {s}")
        return 0
    if key:
        print(json.dumps(co.profile(key), indent=2, ensure_ascii=False))
        return 0
    for k, c in co.ranked():
        sols = [s for s, ck in COMPANY_OF.items() if ck == k]
        reg = c.get("registry") or {}
        print(f"{c.get('priority', '-')}. {c['name']:20s} {c['sector'][:46]:46s} orgnr={c.get('orgnr') or '?':10s} "
              f"emp={reg.get('employees', '?')!s:6s} demos={','.join(sols)}")
    return 0


def cmd_prefetch() -> int:
    for name, meta in REGISTRY.items():
        if name == "traffic_hourly":
            continue
        try:
            df, src = meta["fn"]()
            flag = "OK " if src in ("live", "cache") else "-- "
            print(f"{flag}{name:18s} {src:9s} rows={len(df):6d}  ({meta['source']})")
        except Exception as e:
            print(f"ERR {name:18s} {e}")
    print("Workflow data windows:")
    for label, fn in WORKFLOW_WARM:
        try:
            df, src = fn()
            flag = "OK " if src in ("live", "cache") else "-- "
            print(f"{flag}{label:30s} {src:9s} rows={len(df):6d}")
        except Exception as e:
            print(f"ERR {label:30s} {e}")
    return 0


def cmd_probe(md: str | None) -> int:
    from .connectors.probes import markdown, run_all
    res = run_all()
    for r in res:
        print(f"{r['status']:8s} {r['probe']:13s} {r['detail']}")
    if md:
        Path(md).write_text(markdown(res))
    return 1 if any(r["status"] == "fail" for r in res) else 0


def cmd_pull_data() -> int:
    """Fetch the cache tarball from the GitHub release: gh CLI if present (works on private repos), else HTTPS."""
    cache = settings().cache_dir
    tmp = Path(tempfile.mkdtemp())
    tgz = tmp / DATA_ASSET
    if shutil.which("gh"):
        r = subprocess.run(["gh", "release", "download", DATA_TAG, "-R", REPO, "-p", DATA_ASSET, "-D", str(tmp), "--clobber"])
        ok = r.returncode == 0 and tgz.exists()
    else:
        ok = False
    if not ok:
        try:
            urllib.request.urlretrieve(f"https://github.com/{REPO}/releases/download/{DATA_TAG}/{DATA_ASSET}", tgz)
            ok = True
        except Exception as e:
            print(f"no data release yet ({e}). Run the fetch-data workflow on GitHub first.")
            return 1
    cache.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz) as tf:
        safe = []
        for m in tf.getmembers():
            if not m.isfile():
                continue
            name = m.name
            while name.startswith("./"):
                name = name[2:]
            if not name or name.startswith(("/", "..")) or ".." in name.split("/"):
                continue
            m.name = name
            safe.append(m)
        responses = [m for m in safe if m.name.startswith("cache/")]
        for m in responses:
            m.name = m.name[len("cache/"):]
        tf.extractall(cache, members=responses, filter="data")
        reg = next((m for m in safe if m.name == "registry/companies_registry.json"), None)
        if reg is not None:
            co.REGISTRY.write_bytes(tf.extractfile(reg).read())
    print(f"pulled {len(responses)} cached responses into {cache}/" + (" + company registry" if reg is not None else ""))
    return 0


def cmd_system(as_json: bool) -> int:
    from . import system
    snap = system.snapshot()
    if as_json:
        print(json.dumps(snap, indent=2, ensure_ascii=False))
        return 0
    h = snap["health"]
    print(f"NORA Decision System · {h['tools_ready']}/{h['tools_total']} tools ready · {h['layers']} layers · "
          f"{h['workflows']} workflows · {h['mcp_tools']} MCP tools")
    print(f"mode: {'offline' if h['offline'] else 'live with fallback'} · cache: {h['cache_files']} files · runs: {h['runs']}")
    for layer in snap["layers"]:
        print(f"  {layer['id']} {layer['name']:10s} {layer['ready_count']:2d}/{layer['tool_count']:2d} ready  {layer['tagline']}")
    print("\nworkflows: " + ", ".join(d["id"] for d in snap["demos"]))
    return 0


def cmd_workflow(names: list[str], as_json: bool) -> int:
    from . import system
    targets = list(SOLUTIONS) if names in ([], ["all"]) else names
    for n in targets:
        if n not in SOLUTIONS:
            print(f"unknown workflow {n}; choose from {', '.join(SOLUTIONS)}")
            return 2
    records = [system.run_workflow(n) for n in targets]
    if as_json:
        print(json.dumps(records if len(records) != 1 else records[0], indent=2, ensure_ascii=False))
    else:
        for run in records:
            if run["all_passed"]:
                print(f"[{run['company']}] {run['checks_passed']}/{len(run['checks'])} gates · "
                      f"{run['runtime_s']:.2f} s · {run['data_level']} data")
                print(f"  run:    {run['run_id']}")
                print(f"  brief:  {run['run_dir']}/brief.html")
            else:
                print(f"[{run['company']}] REFUSED · {run['run_id']}")
                print(f"  reason: {run['refused']}")
                print(f"  folder: {run['run_dir']}/")
    return 0 if all(r["all_passed"] for r in records) else 1


def cmd_contracts(as_json: bool) -> int:
    from . import contracts
    st = contracts.status()
    if as_json:
        print(json.dumps(st, indent=2, ensure_ascii=False))
        return 0
    print(f"contracts: {st['count']} stored · {st['drift_count']} drift events" + (f" · updated {st['updated_at']}" if st.get("updated_at") else ""))
    for name, meta in sorted(st.get("contracts", {}).items()):
        print(f"  {name:22s} {meta.get('last_source', '-'):9s} rows={meta.get('rows', 0):<6d} "
              f"validated={meta.get('last_validated_utc', '-')} snapshots={len(meta.get('snapshots', []))}")
    for event in st.get("drift", [])[-10:]:
        print(f"  DRIFT {event.get('at')} {event.get('contract')} {event.get('kind')}: {event.get('detail')}")
    return 0


def cmd_backtest(as_json: bool) -> int:
    from .backtest_gate import run_gate
    result = run_gate(write=True)
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"last-winter backtest gate · {result['workflows']} workflows · synthetic method check")
        for name, row in result["results"].items():
            cal = row["calibration"]
            print(f"  {name:16s} regret={row['regret']:<12g} ({row['regret_reference']:8s}) "
                  f"{cal}={row['calibration_value']:<8g} {'ok' if row['calibration_passed'] else 'FAIL'}")
        print(f"report: {result['report']}")
    if result["errors"]:
        for err in result["errors"]:
            print(f"FAIL: {err}")
    return 0 if result["passed"] else 1


def cmd_decision(args) -> int:
    from . import decisions
    if args.decision_cmd == "list":
        rows = decisions.list_decisions(args.status)
        if not rows:
            print("no decisions stored")
            return 0
        for d in rows:
            outcome = d.get("outcome") or {}
            print(f"{d['decision_id']} {d['status']:8s} {d.get('demo'):16s} run={d['run_id']} "
                  f"owner={d['owner']} review={d['review_date']} choice={d['choice']}")
            if outcome:
                print(f"  outcome: observed={outcome.get('observed_value')} "
                      f"regret={outcome.get('measured_regret')} ({outcome.get('regret_kind')})")
        return 0
    if args.decision_cmd == "record":
        d = decisions.record_decision(args.run, args.choice, args.owner, args.review_date,
                                      kpi=args.kpi, direction=args.direction, notes=args.notes)
        print(json.dumps(d, indent=2, ensure_ascii=False))
        return 0
    if args.decision_cmd == "outcome":
        d = decisions.record_outcome(args.decision_id, args.observed,
                                     counterfactual_value=args.counterfactual, note=args.note)
        print(json.dumps(d, indent=2, ensure_ascii=False))
        return 0
    return 2


def cmd_serve(host: str, port: int) -> int:
    from .web import serve
    serve(host, port)
    return 0


def cmd_workers(worker_id: str | None, as_json: bool) -> int:
    from .control import get_worker, list_workers
    if worker_id:
        try:
            worker = get_worker(worker_id)
        except ValueError as exc:
            print(str(exc))
            return 2
        print(json.dumps(worker.as_dict(), indent=2))
        return 0
    workers = list_workers()
    if as_json:
        print(json.dumps(workers, indent=2))
    else:
        for worker in workers:
            print(f"{worker['id']:20s} {worker['stage']:24s} {worker['runtime']}")
    return 0


def cmd_jobs(args) -> int:
    from .config import settings
    from .control import JobLimitError, JobRunner, JobStore
    store = JobStore(settings().out_dir / "control" / "jobs.json")
    if args.jobs_cmd == "list":
        try:
            jobs = store.list(args.limit)
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 1
        if args.json_out:
            print(json.dumps(jobs, indent=2))
        else:
            for job in jobs:
                print(f"{job['job_id']} {job['kind']:12s} {job['status']:9s} run={job.get('run_id') or '-'}")
        return 0
    if args.jobs_cmd == "show":
        job = store.get(args.job_id)
        if job is None:
            print(json.dumps({"error": "job not found"}))
            return 1
        print(json.dumps(job, indent=2))
        return 0
    if args.jobs_cmd == "run":
        runner = JobRunner()
        try:
            job = runner.submit_and_execute("workflow_run", {"demo": args.demo}, actor="cli")
        except (JobLimitError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 2
        print(json.dumps(job, indent=2))
        return 0 if job.get("status") == "succeeded" else 1
    return 2


def cmd_raven(run_id: str, as_json: bool) -> int:
    from .raven import review_run
    from .system import load_run
    record = load_run(run_id)
    review = review_run(record, run_id=run_id)
    if as_json:
        print(json.dumps(review, indent=2, ensure_ascii=False))
    else:
        print(f"run {run_id}: {review['verdict']} (operational approval: false)")
        for finding in review["findings"]:
            print(f"  {finding['status']:7s} {finding['question']}: {finding['detail']}")
    return 0 if record is not None else 1


def cmd_visual(args) -> int:
    from .visual import VisualStore, scene_from_osm_output
    store = VisualStore(settings().out_dir)
    if args.visual_cmd == "render":
        try:
            manifest = store.render(scene_from_osm_output(args.osm, scene_id=args.scene_id))
            integrity = store.verify(manifest["scene_id"])
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 2
        if args.json_out:
            print(json.dumps({"manifest": manifest, "integrity": integrity}, indent=2, ensure_ascii=False))
        else:
            print(f"scene {manifest['scene_id']}: {manifest['evidence_tier']} · {manifest['claim_scope']} · "
                  f"integrity {'pass' if integrity['integrity_passed'] else 'FAIL'}")
            print(f"  folder: {store.scene_dir(manifest['scene_id'])}")
            print("  operational approval: false")
        return 0 if integrity["integrity_passed"] else 1
    if args.visual_cmd == "list":
        try:
            scenes = store.list_scenes(args.limit)
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 1
        if args.json_out:
            print(json.dumps(scenes, indent=2, ensure_ascii=False))
        else:
            if not scenes:
                print("no visual scenes stored")
            for scene in scenes:
                print(f"{scene['scene_id']:24s} {scene.get('evidence_tier') or '-':3s} "
                      f"{scene.get('claim_scope') or '-':18s} {scene.get('title', '')}")
        return 0
    if args.visual_cmd == "verify":
        integrity = store.verify(args.scene_id)
        if args.json_out:
            print(json.dumps(integrity, indent=2, ensure_ascii=False))
        else:
            print(f"scene {args.scene_id}: integrity {'pass' if integrity['integrity_passed'] else 'FAIL'}")
            if integrity.get("failed_checks"):
                print("  failed: " + ", ".join(integrity["failed_checks"]))
            print("  operational approval: false")
        return 0 if integrity["integrity_passed"] else 1
    return 2


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.ERROR)
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "osm":
        from .osm.cli import main as osm_main
        return osm_main(argv[1:])
    p = argparse.ArgumentParser(prog="nbd")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("names", nargs="*")
    c = sub.add_parser("companies"); c.add_argument("key", nargs="?"); c.add_argument("--enrich", action="store_true")
    pr = sub.add_parser("probe"); pr.add_argument("--md")
    sy = sub.add_parser("system"); sy.add_argument("--json", action="store_true", dest="json_out")
    wf = sub.add_parser("workflow"); wf.add_argument("names", nargs="*"); wf.add_argument("--json", action="store_true", dest="json_out")
    sv = sub.add_parser("serve"); sv.add_argument("--host", default="127.0.0.1"); sv.add_argument("--port", type=int, default=3000)
    co_p = sub.add_parser("contracts"); co_p.add_argument("--json", action="store_true", dest="json_out")
    bt = sub.add_parser("backtest"); bt.add_argument("--json", action="store_true", dest="json_out")
    dec = sub.add_parser("decision")
    dsub = dec.add_subparsers(dest="decision_cmd", required=True)
    dl = dsub.add_parser("list"); dl.add_argument("--status", choices=["open", "reviewed"])
    dr = dsub.add_parser("record")
    dr.add_argument("--run", required=True); dr.add_argument("--choice", required=True)
    dr.add_argument("--owner", required=True); dr.add_argument("--review-date", required=True)
    dr.add_argument("--kpi"); dr.add_argument("--direction", choices=["min", "max"])
    dr.add_argument("--notes", default="")
    do = dsub.add_parser("outcome")
    do.add_argument("decision_id"); do.add_argument("--observed", type=float, required=True)
    do.add_argument("--counterfactual", type=float); do.add_argument("--note", default="")
    sub.add_parser("osm", help="OSM digital twin slice commands")
    sub.add_parser("prefetch"); sub.add_parser("sources"); sub.add_parser("pull-data")
    cap = sub.add_parser("capabilities", help="Search curated scientific tool and API candidates")
    cap.add_argument("query", nargs="?", default="")
    cap.add_argument("--executable", action="store_true")
    cap.add_argument("--limit", type=int, default=50)
    verify = sub.add_parser("verify-run", help="Recheck a stored scientific run's output hashes")
    verify.add_argument("run_id")
    wk = sub.add_parser("workers", help="Worker and runtime manifests with promotion stage")
    wk.add_argument("worker_id", nargs="?")
    wk.add_argument("--json", action="store_true", dest="json_out")
    jr = sub.add_parser("jobs", help="Bounded control-plane jobs")
    jsub = jr.add_subparsers(dest="jobs_cmd", required=True)
    jl = jsub.add_parser("list")
    jl.add_argument("--limit", type=int, default=20)
    jl.add_argument("--json", action="store_true", dest="json_out")
    js = jsub.add_parser("show")
    js.add_argument("job_id")
    jrun = jsub.add_parser("run")
    jrun.add_argument("demo")
    rv = sub.add_parser("raven", help="Scientific critique of one stored run")
    rv.add_argument("run_id")
    rv.add_argument("--json", action="store_true", dest="json_out")
    vis = sub.add_parser("visual", help="Render and verify scientific visual scenes")
    vsub = vis.add_subparsers(dest="visual_cmd", required=True)
    vr = vsub.add_parser("render", help="Render an OSM twin slice as a visual scene")
    vr.add_argument("--osm", required=True, help="OSM twin slice output folder")
    vr.add_argument("--scene-id")
    vr.add_argument("--json", action="store_true", dest="json_out")
    vl = vsub.add_parser("list", help="List stored visual scenes")
    vl.add_argument("--limit", type=int, default=50)
    vl.add_argument("--json", action="store_true", dest="json_out")
    vv = vsub.add_parser("verify", help="Recheck a stored visual scene packet")
    vv.add_argument("scene_id")
    vv.add_argument("--json", action="store_true", dest="json_out")
    a = p.parse_args(argv)
    if a.cmd == "capabilities":
        from .capabilities import search_capabilities
        print(json.dumps([item.as_dict() for item in search_capabilities(
            a.query, limit=a.limit, executable_only=a.executable)], indent=2, ensure_ascii=False))
        return 0
    if a.cmd == "verify-run":
        from .system import load_run
        run = load_run(a.run_id)
        if run is None:
            print(json.dumps({"error": "run not found"}))
            return 1
        integrity = run.get("science_integrity")
        print(json.dumps({"claim_scope": run["claim_scope"], "operational_approved": False,
                          "science": run.get("science"), "integrity": integrity}, indent=2))
        return 0 if integrity and integrity.get("integrity_passed") else 1
    if a.cmd == "demo":
        return cmd_demo(a.names)
    if a.cmd == "companies":
        return cmd_companies(a.key, a.enrich)
    if a.cmd == "probe":
        return cmd_probe(a.md)
    if a.cmd == "prefetch":
        return cmd_prefetch()
    if a.cmd == "pull-data":
        return cmd_pull_data()
    if a.cmd == "system":
        return cmd_system(a.json_out)
    if a.cmd == "workflow":
        return cmd_workflow(a.names, a.json_out)
    if a.cmd == "contracts":
        return cmd_contracts(a.json_out)
    if a.cmd == "backtest":
        return cmd_backtest(a.json_out)
    if a.cmd == "decision":
        return cmd_decision(a)
    if a.cmd == "serve":
        return cmd_serve(a.host, a.port)
    if a.cmd == "workers":
        return cmd_workers(a.worker_id, a.json_out)
    if a.cmd == "jobs":
        return cmd_jobs(a)
    if a.cmd == "raven":
        return cmd_raven(a.run_id, a.json_out)
    if a.cmd == "visual":
        return cmd_visual(a)
    for name, meta in REGISTRY.items():
        print(f"{name:18s} {meta['source']}" + (f"  needs {meta['key']}" if meta["key"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
