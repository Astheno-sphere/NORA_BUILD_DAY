"""Event-scale winter scenario accounting. No operational treatment recommendation."""

import numpy as np


def salt_budget(service_km, width_m, dose_g_m2, residual_g_m2, loss_fraction):
    """Per-segment kg. The metres/km and grams/kg conversions cancel."""
    lengths = np.asarray(service_km, dtype=float)
    if (not np.isfinite([width_m, dose_g_m2, residual_g_m2, loss_fraction]).all()
            or width_m <= 0 or min(dose_g_m2, residual_g_m2) < 0
            or not 0 <= loss_fraction <= 1 or not np.isfinite(lengths).all()
            or (lengths < 0).any()):
        raise ValueError("invalid salt scenario dimensions, dose, residual or loss fraction")
    applied = lengths * width_m * dose_g_m2
    initial = lengths * width_m * residual_g_m2
    lost = (initial + applied) * loss_fraction
    return {"salt_initial_kg": initial, "salt_applied_kg": applied,
            "salt_loss_kg": lost, "salt_remaining_kg": initial + applied - lost}


def route_timeline(routes, distance, service, demand, speed_kmh, hopper_kg):
    """For pre-audited routes only. Depot is node 0, segment rows are zero-based."""
    cols = {key: np.zeros(len(demand)) for key in
            ("start_min", "finish_min", "stop_order", "hopper_deficit_kg")}
    fleet_km = deficit = 0.0
    overloaded = 0
    for route in routes:
        km = used = 0.0
        prev = 0
        for stop, node in enumerate(route, 1):
            row = node - 1
            km += distance[prev, node]
            cols["stop_order"][row] = stop
            cols["start_min"][row] = km * 60 / speed_kmh
            km += service[node]
            cols["finish_min"][row] = km * 60 / speed_kmh
            used += demand[row]
            cols["hopper_deficit_kg"][row] = max(0.0, used - hopper_kg)
            prev = node
        fleet_km += km + distance[prev, 0]
        deficit += max(0.0, used - hopper_kg)
        overloaded += int(used > hopper_kg)
    return cols, {"fleet_hours_optimised": float(fleet_km / speed_kmh),
                  "trucks_over_capacity": float(overloaded), "hopper_deficit_kg": float(deficit)}
