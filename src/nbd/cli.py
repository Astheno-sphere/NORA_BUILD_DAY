"""nbd: command line for the NORA Build Day toolkit.

    nbd demo all | nbd demo glitre_choices vegvesen_winter
    nbd companies [key] [--enrich]
    nbd sources | nbd probe [--md FILE] | nbd prefetch
    nbd pull-data          download the data release built by the fetch-data workflow into .cache/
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
from .connectors import REGISTRY
from .solutions import COMPANY_OF, SOLUTIONS

REPO = "Astheno-sphere/NORA_BUILD_DAY"
DATA_TAG = "data-latest"
DATA_ASSET = "nbd-cache.tar.gz"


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
        safe = [m for m in tf.getmembers() if m.isfile() and not m.name.startswith(("/", "..")) and ".." not in m.name]
        responses = [m for m in safe if m.name.startswith("cache/")]
        for m in responses:
            m.name = m.name[len("cache/"):]
        tf.extractall(cache, members=responses, filter="data")
        reg = next((m for m in safe if m.name == "registry/companies_registry.json"), None)
        if reg is not None:
            co.REGISTRY.write_bytes(tf.extractfile(reg).read())
    print(f"pulled {len(responses)} cached responses into {cache}/" + (" + company registry" if reg is not None else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.ERROR)
    p = argparse.ArgumentParser(prog="nbd")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("names", nargs="*")
    c = sub.add_parser("companies"); c.add_argument("key", nargs="?"); c.add_argument("--enrich", action="store_true")
    pr = sub.add_parser("probe"); pr.add_argument("--md")
    sub.add_parser("prefetch"); sub.add_parser("sources"); sub.add_parser("pull-data")
    a = p.parse_args(argv)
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
    for name, meta in REGISTRY.items():
        print(f"{name:18s} {meta['source']}" + (f"  needs {meta['key']}" if meta["key"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
