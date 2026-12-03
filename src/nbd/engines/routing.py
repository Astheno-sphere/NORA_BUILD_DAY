"""Vehicle routing: capacitated VRP for road maintenance fleets, service vessels, inspection crews.

OR-Tools when installed (same solver offshore_simulations uses as its independent second router);
otherwise a nearest-neighbour + 2-opt heuristic so the module always runs.

    routes, info = solve_cvrp(dist_matrix, demand, capacity, n_vehicles, max_route=..)
"""

from __future__ import annotations

import numpy as np


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(a))


def distance_matrix(lon: np.ndarray, lat: np.ndarray, detour: float = 1.3) -> np.ndarray:
    """Great-circle km times a road detour factor (swap for a real road graph from OSM / NVDB)."""
    return haversine_km(lon[:, None], lat[:, None], lon[None, :], lat[None, :]) * detour


def route_length(route: list[int], D: np.ndarray, depot: int = 0) -> float:
    path = [depot] + route + [depot]
    return float(sum(D[a, b] for a, b in zip(path[:-1], path[1:])))


def _two_opt(route: list[int], D: np.ndarray, depot: int = 0) -> list[int]:
    best = route[:]
    improved = True
    while improved:
        improved = False
        for i in range(len(best) - 1):
            for j in range(i + 2, len(best) + 1):
                cand = best[:i] + best[i:j][::-1] + best[j:]
                if route_length(cand, D, depot) + 1e-9 < route_length(best, D, depot):
                    best, improved = cand, True
    return best


def heuristic_cvrp(D, demand, capacity, n_vehicles, depot=0, max_route=np.inf):
    todo = set(range(len(D))) - {depot}
    routes = []
    for _ in range(n_vehicles):
        r, load, here = [], 0.0, depot
        while True:
            cands = [j for j in todo if load + demand[j] <= capacity
                     and route_length(r + [j], D, depot) <= max_route]
            if not cands:
                break
            j = min(cands, key=lambda k: D[here, k])
            r.append(j); load += demand[j]; todo.discard(j); here = j
        routes.append(_two_opt(r, D, depot) if len(r) > 2 else r)
    return routes, sorted(todo)


def solve_cvrp(D: np.ndarray, demand: np.ndarray, capacity: float, n_vehicles: int, depot: int = 0,
               max_route: float = np.inf, time_limit_s: int = 10) -> tuple[list[list[int]], dict]:
    """Returns (routes without depot, info). info['unserved'] lists nodes that did not fit."""
    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    except ImportError:
        routes, unserved = heuristic_cvrp(D, demand, capacity, n_vehicles, depot, max_route)
        return routes, {"solver": "nn+2opt", "unserved": unserved,
                        "total_km": sum(route_length(r, D, depot) for r in routes)}

    scale = 100  # OR-Tools wants integers: 10 m resolution
    n = len(D)
    mgr = pywrapcp.RoutingIndexManager(n, n_vehicles, depot)
    rm = pywrapcp.RoutingModel(mgr)
    Di = np.rint(D * scale).astype(int)
    cb = rm.RegisterTransitCallback(lambda i, j: int(Di[mgr.IndexToNode(i), mgr.IndexToNode(j)]))
    rm.SetArcCostEvaluatorOfAllVehicles(cb)
    dem = np.rint(np.asarray(demand) * scale).astype(int)
    dcb = rm.RegisterUnaryTransitCallback(lambda i: int(dem[mgr.IndexToNode(i)]))
    rm.AddDimensionWithVehicleCapacity(dcb, 0, [int(capacity * scale)] * n_vehicles, True, "load")
    if np.isfinite(max_route):
        rm.AddDimension(cb, 0, int(max_route * scale), True, "dist")
    penalty = int(Di.max() * 10)
    for node in range(n):
        if node != depot:
            rm.AddDisjunction([mgr.NodeToIndex(node)], penalty)   # may skip a node, at a high cost
    p = pywrapcp.DefaultRoutingSearchParameters()
    p.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    p.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    p.time_limit.seconds = time_limit_s
    sol = rm.SolveWithParameters(p)
    if sol is None:
        routes, unserved = heuristic_cvrp(D, demand, capacity, n_vehicles, depot, max_route)
        return routes, {"solver": "nn+2opt (ortools found nothing)", "unserved": unserved,
                        "total_km": sum(route_length(r, D, depot) for r in routes)}
    routes, served = [], set()
    for v in range(n_vehicles):
        i, r = rm.Start(v), []
        while not rm.IsEnd(i):
            node = mgr.IndexToNode(i)
            if node != depot:
                r.append(node); served.add(node)
            i = sol.Value(rm.NextVar(i))
        routes.append(r)
    unserved = sorted(set(range(n)) - served - {depot})
    return routes, {"solver": "ortools GLS", "unserved": unserved,
                    "total_km": sum(route_length(r, D, depot) for r in routes)}
