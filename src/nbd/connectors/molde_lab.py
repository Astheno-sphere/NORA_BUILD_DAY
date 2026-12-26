"""Snapshot adapter. Fetch once, include the exact consumed rows in the run request."""
from collections import deque

from ..config import settings
from ..science import sha256_file


def network():
    from ..osm.graph import RoadGraph, haversine_m
    path = settings().out_dir / "osm" / "molde" / "graph.parquet"
    if not path.is_file():
        raise ValueError("Missing graph. Prepare the Molde slice with nbd osm slice first.")
    graph = RoadGraph.from_parquet(path, manifest={})
    candidates = [n for n in graph.nodes if any(not e.ferry for e, _ in graph.adj[n])]
    if not candidates:
        raise ValueError("No accessible road start")
    depot = min(candidates, key=lambda i: haversine_m((7.159, 62.737), graph.nodes[i]))
    queue, index = deque([depot]), {depot: 0}
    edges, refs, shapes = [], [], []
    while queue:
        a = queue.popleft()
        for edge, direction in graph.adj[a]:
            if edge.ferry or edge.length_m < 1:
                continue
            b = edge.to_node if direction == 1 else edge.from_node
            if b not in index:
                if len(index) >= 36:
                    continue
                index[b] = len(index)
                queue.append(b)
            if len(edges) >= 150:
                raise ValueError("Dense graph exceeds research limit. Import a curated subgraph.")
            # 🔴 MANUAL: verify structures, turn restrictions, environmental zones and depot access.
            edges.append([index[a], index[b], edge.length_m / 1000, "road", False])
            refs.append([edge.edge_id, direction])
            shapes.append(list(edge.geometry[::direction]))
    return dict(nodes=[graph.nodes[i] for i in index], edges=edges, forbidden=[],
                source_edges=refs, shapes=shapes, graph_digest=sha256_file(path),
                attribution="© OpenStreetMap contributors · ODbL 1.0",
                limits="Local sample. Depot assumed. Structures, zones and turns unverified.")


def snapshot(request):
    result = {}
    if request.get("osm") is True:
        result["network"] = network()
    if request.get("met") is True:
        from .live import met_locationforecast
        hours = request.get("hours", 24)
        if type(hours) is not int or not 1 <= hours <= 48:
            raise ValueError("Select 1–48 hours for MET")
        frame, source = met_locationforecast(hours=hours)
        cols = ["air_temperature", "precipitation_mm", "wind_speed"]
        if source not in ("live", "cache") or len(frame) != hours or frame[cols].isna().any().any():
            raise ValueError("No complete MET forecast. Deselect MET for synthetic conditions.")
        if not frame.time.diff().iloc[1:].dt.total_seconds().eq(3600).all():
            raise ValueError("MET timestamps must be contiguous")
        # 🔴 MANUAL: supply measured traffic and radiation before calibration.
        result["weather"] = [list(row) + [0., 100.] for row in frame[cols].to_numpy(float).tolist()]
        result["weather_metadata"] = dict(source=source, provider="MET Norway · Locationforecast",
                                          time=[t.isoformat() for t in frame.time],
                                          assumptions="0 W/m² solar, 100 vehicles/hour. Forecast replay only.")
    return result
