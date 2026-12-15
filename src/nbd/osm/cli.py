"""CLI for the OSM twin slice: nbd osm fetch | slice."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .extract import FETCH_BBOX, VIEW_BBOX, fetch_overpass
from .twin import DEFAULT_META, DEFAULT_OUT, DEFAULT_RAW, SCENARIO_DEPARTURE, SCENARIO_DT_S, SCENARIO_SPEED_FACTOR, run_slice, summary_text


def _parse_bbox(text: str) -> tuple[float, float, float, float]:
    parts = [float(x.strip()) for x in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be min_lon,min_lat,max_lon,max_lat")
    return tuple(parts)  # type: ignore[return-value]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nbd osm", description="OSM digital twin slice commands")
    sub = p.add_subparsers(dest="osm_cmd", required=True)

    fetch = sub.add_parser("fetch", help="fetch and cache the canonical Molde Overpass extract")
    fetch.add_argument("--raw", default=str(DEFAULT_RAW))
    fetch.add_argument("--meta", default=str(DEFAULT_META))
    fetch.add_argument("--bbox", type=_parse_bbox, default=FETCH_BBOX)
    fetch.add_argument("--force", action="store_true")

    sl = sub.add_parser("slice", help="extract graph, route, simulate and render SVG plates")
    sl.add_argument("--raw", default=str(DEFAULT_RAW))
    sl.add_argument("--meta", default=str(DEFAULT_META))
    sl.add_argument("--out", default=str(DEFAULT_OUT))
    sl.add_argument("--from", dest="from_name", default="Molde")
    sl.add_argument("--to", dest="to_name", default="Furneset")
    sl.add_argument("--departure", default=SCENARIO_DEPARTURE)
    sl.add_argument("--speed-factor", type=float, default=SCENARIO_SPEED_FACTOR)
    sl.add_argument("--dt", type=float, default=SCENARIO_DT_S)
    sl.add_argument("--graph-bbox", type=_parse_bbox, default=FETCH_BBOX)
    sl.add_argument("--view-bbox", type=_parse_bbox, default=VIEW_BBOX)
    sl.add_argument("--fetch-missing", action="store_true", help="fetch the raw extract if it is not cached")
    sl.add_argument("--json", action="store_true", dest="json_out")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.osm_cmd == "fetch":
        raw, meta = fetch_overpass(args.raw, args.meta, bbox=args.bbox, force=args.force)
        print(f"osm raw:  {raw}")
        print(f"osm meta: {meta}")
        return 0
    if args.osm_cmd == "slice":
        raw_path = Path(args.raw)
        if not raw_path.exists() and args.fetch_missing:
            fetch_overpass(args.raw, args.meta)
        result = run_slice(
            args.out,
            raw_path=args.raw,
            meta_path=args.meta,
            start_name=args.from_name,
            end_name=args.to_name,
            departure=args.departure,
            speed_factor=args.speed_factor,
            dt_s=args.dt,
            graph_bbox=args.graph_bbox,
            view_bbox=args.view_bbox,
        )
        if args.json_out:
            print(json.dumps(result["manifest"], indent=2, ensure_ascii=False))
        else:
            print(summary_text(result))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
