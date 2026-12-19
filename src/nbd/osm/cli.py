"""CLI for the OSM twin slice: nbd osm fetch | slice."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .extract import CONTEXT_BBOX, FETCH_BBOX, VIEW_BBOX, fetch_overpass
from .pbf import PBF_PATH, load_pbf, write_pbf_cache
from .timetable import TIMETABLE_CACHE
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

    pbf = sub.add_parser("pbf", help="ingest a PBF extract into the cached raw JSON")
    pbf.add_argument("--pbf", default=str(PBF_PATH))
    pbf.add_argument("--raw", default=str(DEFAULT_RAW))
    pbf.add_argument("--meta", default=str(DEFAULT_META))
    pbf.add_argument("--bbox", type=_parse_bbox, default=FETCH_BBOX)
    pbf.add_argument("--context-bbox", type=_parse_bbox, default=CONTEXT_BBOX)
    pbf.add_argument("--json", action="store_true", dest="json_out")

    sl = sub.add_parser("slice", help="extract graph, route, simulate and render SVG plates")
    sl.add_argument("--raw", default=str(DEFAULT_RAW))
    sl.add_argument("--meta", default=str(DEFAULT_META))
    sl.add_argument("--pbf", default=None, help="read this PBF instead of the cached Overpass JSON")
    sl.add_argument("--out", default=str(DEFAULT_OUT))
    sl.add_argument("--from", dest="from_name", default="Molde")
    sl.add_argument("--to", dest="to_name", default="Furneset")
    sl.add_argument("--departure", default=SCENARIO_DEPARTURE)
    sl.add_argument("--speed-factor", type=float, default=SCENARIO_SPEED_FACTOR)
    sl.add_argument("--dt", type=float, default=SCENARIO_DT_S)
    sl.add_argument("--graph-bbox", type=_parse_bbox, default=FETCH_BBOX)
    sl.add_argument("--view-bbox", type=_parse_bbox, default=VIEW_BBOX)
    sl.add_argument("--fetch-missing", action="store_true", help="fetch the raw extract if it is not cached")
    sl.add_argument("--no-timetable", action="store_true", help="use OSM interval / 2 instead of Entur departures")
    sl.add_argument("--timetable-cache", default=str(TIMETABLE_CACHE))
    sl.add_argument("--json", action="store_true", dest="json_out")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.osm_cmd == "fetch":
        raw, meta = fetch_overpass(args.raw, args.meta, bbox=args.bbox, force=args.force)
        print(f"osm raw:  {raw}")
        print(f"osm meta: {meta}")
        return 0
    if args.osm_cmd == "pbf":
        raw, meta = load_pbf(args.pbf, bbox=args.bbox, context_bbox=args.context_bbox)
        raw_file, meta_file = write_pbf_cache(raw, meta, args.raw, args.meta)
        if args.json_out:
            print(json.dumps(meta, indent=2, ensure_ascii=False))
        else:
            print(f"pbf:  {args.pbf}")
            print(f"raw:  {raw_file}")
            print(f"meta: {meta_file}")
            print(f"elements: {len(raw.get('elements', []))} · header {meta.get('pbf_header_timestamp')} · sha256 {str(meta.get('pbf_sha256'))[:16]}…")
        return 0
    if args.osm_cmd == "slice":
        raw_path = Path(args.raw)
        if args.pbf is None and not raw_path.exists() and args.fetch_missing:
            fetch_overpass(args.raw, args.meta)
        result = run_slice(
            args.out,
            raw_path=args.raw,
            meta_path=args.meta,
            pbf_path=args.pbf,
            start_name=args.from_name,
            end_name=args.to_name,
            departure=args.departure,
            speed_factor=args.speed_factor,
            dt_s=args.dt,
            graph_bbox=args.graph_bbox,
            view_bbox=args.view_bbox,
            timetable=not args.no_timetable,
            timetable_cache=args.timetable_cache,
        )
        if args.json_out:
            print(json.dumps(result["manifest"], indent=2, ensure_ascii=False))
        else:
            print(summary_text(result))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
