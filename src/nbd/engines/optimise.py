"""Optimisation models on scipy's HiGHS (LP / MILP). No commercial solver needed.

battery_dispatch  - FUSen, Glitre: charge cheap, discharge dear, shave the monthly peak
knapsack_select   - Vegvesen, Statsbygg: best portfolio of measures under a budget
speed_plan        - Grieg: slow steaming within time windows (convex fuel curve, piecewise)
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp
from scipy.sparse import lil_matrix


def battery_dispatch(price: np.ndarray, load: np.ndarray, pv: np.ndarray | None = None,
                     cap_kwh: float = 500.0, p_kw: float = 250.0, eta: float = 0.92,
                     soc0: float = 0.5, peak_tariff_nok_per_kw: float = 0.0,
                     allow_export: bool = True, export_price_factor: float = 0.9,
                     import_limit_kw: float | None = None, over_limit_penalty: float = 50.0) -> dict:
    """LP over T hours. Variables per hour: charge c, discharge d, soc s, import g, export x; plus peak P.

    min  sum price*g - factor*price*x + tariff*P
    s.t. load - pv + c - d = g - x          (power balance)
         s_t = s_{t-1} + eta*c - d/eta        (state of charge)
         g_t <= P                              (peak import)
    """
    T = len(price)
    pv = np.zeros(T) if pv is None else np.asarray(pv, float)
    # variable layout: c[0:T] d[T:2T] s[2T:3T] g[3T:4T] x[4T:5T] P[5T] o[5T+1:6T+1] (import over limit)
    n = 6 * T + 1
    C, D, S, G, X, P, O = 0, T, 2 * T, 3 * T, 4 * T, 5 * T, 5 * T + 1
    cost = np.zeros(n)
    cost[G:G + T] = price
    cost[X:X + T] = -export_price_factor * price
    cost[P] = peak_tariff_nok_per_kw
    cost[O:O + T] = over_limit_penalty if import_limit_kw is not None else 0.0

    A_eq = lil_matrix((2 * T, n)); b_eq = np.zeros(2 * T)
    for t in range(T):
        A_eq[t, C + t] = 1; A_eq[t, D + t] = -1; A_eq[t, G + t] = -1; A_eq[t, X + t] = 1
        b_eq[t] = pv[t] - load[t]
        r = T + t
        A_eq[r, S + t] = 1; A_eq[r, C + t] = -eta; A_eq[r, D + t] = 1 / eta
        if t > 0:
            A_eq[r, S + t - 1] = -1
        else:
            b_eq[r] = soc0 * cap_kwh
    A_ub = lil_matrix((2 * T + 1, n)); b_ub = np.zeros(2 * T + 1)
    for t in range(T):
        A_ub[t, G + t] = 1; A_ub[t, P] = -1
        if import_limit_kw is not None:           # g_t - o_t <= limit  (o_t = overload, penalised)
            A_ub[T + t, G + t] = 1; A_ub[T + t, O + t] = -1; b_ub[T + t] = import_limit_kw
    A_ub[2 * T, S + T - 1] = -1; b_ub[2 * T] = -soc0 * cap_kwh  # end at least where we started

    bounds = [(0, p_kw)] * T + [(0, p_kw)] * T + [(0, cap_kwh)] * T + [(0, None)] * T \
        + [(0, None if allow_export else 0)] * T + [(0, None)] + [(0, None)] * T
    res = linprog(cost, A_ub=A_ub.tocsr(), b_ub=b_ub, A_eq=A_eq.tocsr(), b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(res.message)
    v = res.x
    net = load - pv
    base_import = np.clip(net, 0, None)
    base_export = np.clip(-net, 0, None)
    base_cost = float(price @ base_import - export_price_factor * price @ base_export
                      + peak_tariff_nok_per_kw * base_import.max())
    return {
        "charge": v[C:C + T], "discharge": v[D:D + T], "soc": v[S:S + T], "grid_import": v[G:G + T],
        "grid_export": v[X:X + T], "peak_kw": v[P], "cost": float(res.fun), "base_cost": base_cost,
        "base_peak_kw": float(base_import.max()), "overload": v[O:O + T],
    }


def knapsack_select(value: np.ndarray, cost: np.ndarray, budget: float,
                    max_items: int | None = None) -> np.ndarray:
    """Binary selection maximising value under a budget. Returns a boolean mask."""
    n = len(value)
    cons = [LinearConstraint(np.asarray(cost, float)[None, :], -np.inf, budget)]
    if max_items:
        cons.append(LinearConstraint(np.ones((1, n)), 0, max_items))
    res = milp(c=-np.asarray(value, float), constraints=cons, integrality=np.ones(n), bounds=Bounds(0, 1))
    if not res.success:
        raise RuntimeError(res.message)
    return res.x > 0.5


def speed_plan(distance_nm: np.ndarray, window_h: np.ndarray, v_min: float = 9.0, v_max: float = 16.0,
               k: float = 0.0006, n_pts: int = 15, total_slack_h: float = 0.0) -> dict:
    """Choose a speed per leg. Fuel per leg ~ k * d * v^2 (cubic power law times time d/v).

    Speeds are a convex-combination of breakpoints per leg (exact for convex fuel). The
    schedule constraint is on the TOTAL time (sum of windows + slack), so the model can
    slow down on long legs and speed up on short ones.
    """
    L = len(distance_nm)
    vs = np.linspace(v_min, v_max, n_pts)
    n = L * n_pts
    fuel = np.concatenate([k * d * vs ** 2 for d in distance_nm])
    hours = np.concatenate([d / vs for d in distance_nm])
    A_eq = np.zeros((L, n))
    for i in range(L):
        A_eq[i, i * n_pts:(i + 1) * n_pts] = 1
    cons = [LinearConstraint(A_eq, 1, 1),
            LinearConstraint(hours[None, :], 0, float(np.sum(window_h)) + total_slack_h)]
    res = milp(c=fuel, constraints=cons, integrality=np.zeros(n), bounds=Bounds(0, 1))
    if not res.success:
        raise RuntimeError(res.message)
    w = res.x.reshape(L, n_pts)
    speed = w @ vs
    leg_fuel = np.array([k * d * (w[i] @ vs ** 2) for i, d in enumerate(distance_nm)])
    base_speed = distance_nm / window_h       # sail each leg exactly on its own window
    base_fuel = k * distance_nm * base_speed ** 2
    return {"speed_kn": speed, "fuel_t": leg_fuel, "base_speed_kn": base_speed, "base_fuel_t": base_fuel}
