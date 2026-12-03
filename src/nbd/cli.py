"""nbd demo all | nbd demo fusen | nbd prefetch | nbd sources"""

from __future__ import annotations

import argparse
import logging
import sys

from .config import settings
from .connectors import REGISTRY
from .solutions import SOLUTIONS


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


def cmd_prefetch() -> int:
    """Hit every connector once so the cache is full before the event."""
    for name, meta in REGISTRY.items():
        if name == "traffic_hourly":
            continue
        try:
            df, src = meta["fn"]()
            flag = "OK " if src in ("live", "cache") else "-- "
            print(f"{flag}{name:16s} {src:9s} rows={len(df):6d}  ({meta['source']})")
        except Exception as e:
            print(f"ERR {name:16s} {e}")
    return 0


def cmd_sources() -> int:
    for name, meta in REGISTRY.items():
        key = f"  needs {meta['key']}" if meta["key"] else ""
        print(f"{name:16s} {meta['source']}{key}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.ERROR)
    p = argparse.ArgumentParser(prog="nbd")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("names", nargs="*")
    sub.add_parser("prefetch"); sub.add_parser("sources")
    a = p.parse_args(argv)
    return {"demo": lambda: cmd_demo(a.names), "prefetch": cmd_prefetch, "sources": cmd_sources}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
