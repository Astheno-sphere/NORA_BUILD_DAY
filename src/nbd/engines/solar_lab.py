"""Experimental annual screening model. Solar-only charging, hourly AC energy in kWh."""
import hashlib
import io
import itertools

import numpy as np
import pandas as pd

# 🔴 MANUAL: replace screening defaults with surveyed roof, module, tariff and warranty values.
# default, lower and upper bounds
FIELDS = {
    "capex_sigma": (.1, 0, 1), "tariff_sigma": (.1, 0, 1),
    "load_growth": (0, -.10, .10), "solar_sigma": (0, 0, .5), "load_sigma": (0, 0, .5),
    "year": (2023, 2000, 2050), "seed": (41, 0, 100000),
    "latitude": (59.91, -90, 90), "longitude": (10.75, -180, 180), "elevation_m": (50, 0, 4000),
    "area_m2": (2400, 1, 1e6), "obstruction": (.08, 0, 1), "tilt": (25, 0, 90),
    "azimuth": (180, 0, 360), "module_W": (430, 10, 2000), "efficiency": (.21, .01, .4),
    "kWp": (300, 1, 100000), "ac_kW": (250, 1, 100000), "inverter_eff": (.97, .1, 1),
    "temp_coeff": (-.004, -.02, 0), "shade": (.04, 0, 1), "soil": (.02, 0, 1),
    "wiring": (.02, 0, 1), "mismatch": (.01, 0, 1), "pv_fade": (.005, 0, .2),
    "kWh": (400, 1, 100000), "kW": (150, 1, 100000), "C_rate": (.5, .01, 5),
    "reserve": (.1, 0, .95), "DoD": (.85, .01, 1), "eta": (.94, .5, 1),
    "forecast_sigma": (.1, 0, 1), "calendar_fade": (.015, 0, .2),
    "cycle_fade": (.00005, 0, .001), "replace_soh": (.75, .4, .99),
    "import_fee": (.35, 0, 10), "export_factor": (.9, 0, 1), "peak_NOK_kW": (90, 0, 1000),
    "pv_NOK_kWp": (9000, 0, 1e6), "battery_NOK_kWh": (3000, 0, 1e6),
    "power_NOK_kW": (700, 0, 1e6), "opex_fraction": (.015, 0, 1),
    "replacement_fraction": (.65, 0, 2), "discount": (.06, 0, .8),
    "life_years": (20, 1, 40), "price_sigma": (.2, 0, 1),
}


def _inputs(p, csv):
    yr = p["year"]
    idx = pd.date_range(f"{yr}-01-01", f"{yr+1}-01-01", freq="h", inclusive="left", tz="Europe/Oslo")
    n = len(idx)
    rng = np.random.default_rng(p["seed"])
    day, hour = idx.dayofyear.to_numpy(), idx.hour.to_numpy()
    seasonal = np.cos(2*np.pi*(day-172)/365.25)
    defaults = {
        "load_kw": 90 + 160*((hour >= 7) & (hour < 18) & (idx.dayofweek.to_numpy() < 5)),
        "spot": .65 - .18*seasonal + .3*((hour >= 16) & (hour < 20)),
        "temp_c": 7 + 10*seasonal + rng.normal(0, 2, n),
        "wind_ms": rng.uniform(1, 6, n), "snow_fraction": np.zeros(n),
    }
    data = {}
    # 🔴 MANUAL: approve the upload destination and provide offset-aware full-year data.
    if csv:
        df = pd.read_csv(io.StringIO(csv))
        if not {"time", "load_kw"}.issubset(df.columns) or not df.time.astype(str).str.contains(
                r"(Z|[+-]\d\d:?\d\d)$", regex=True).all():
            raise ValueError("CSV needs time with explicit UTC offset and load_kw")
        df.index = pd.to_datetime(df.time, utc=True).dt.tz_convert("Europe/Oslo")
        if not df.index.sort_values().equals(idx):
            raise ValueError("Expected every hour of the selected Oslo year exactly once")
        for key in (set(defaults) | {"poa_wm2","pv_observed_kw","import_fee","peak_NOK_kW"}) & set(df):
            values = df[key].reindex(idx).to_numpy(float)
            if not np.isfinite(values).all() or np.max(abs(values)) > 1e7:
                raise ValueError(f"Invalid {key}")
            if key not in ("spot", "temp_c") and values.min() < 0:
                raise ValueError(f"Negative {key}")
            if key == "snow_fraction" and values.max() > 1:
                raise ValueError("snow_fraction exceeds one")
            data[key] = values
    supplied = sorted(data)
    for key in ("import_fee", "peak_NOK_kW"):
        defaults[key] = np.full(n, p[key])
    if "peak_NOK_kW" in data:
        for m in range(1,13):
            if np.ptp(data["peak_NOK_kW"][idx.month == m]) != 0:
                raise ValueError("peak_NOK_kW must be constant within each billing month")
    lat, tilt, az = np.radians([p["latitude"], p["tilt"], p["azimuth"]])
    dec = np.radians(23.44)*np.sin(2*np.pi*(day-81)/365.25)
    ha = np.radians(15*(idx.tz_convert("UTC").hour.to_numpy()+.5-12)+p["longitude"])
    up = np.sin(lat)*np.sin(dec)+np.cos(lat)*np.cos(dec)*np.cos(ha)
    north = np.cos(lat)*np.sin(dec)-np.sin(lat)*np.cos(dec)*np.cos(ha)
    east = -np.cos(dec)*np.sin(ha)
    direct = up*np.cos(tilt)+(north*np.cos(az)+east*np.sin(az))*np.sin(tilt)
    defaults["poa_wm2"] = np.where(up > 0, (800*np.maximum(0, direct)+100*up)
                                  * (1+p["elevation_m"]/12000)*rng.uniform(.3, 1, n), 0)
    a = {**defaults, **data}
    cell = a["temp_c"]+a["poa_wm2"]/(25+6.8*a["wind_ms"])
    losses = np.prod([1-p[k] for k in ("shade", "soil", "wiring", "mismatch")])
    dc = losses*a["poa_wm2"]/1000*(1-a["snow_fraction"])*np.maximum(0, 1+p["temp_coeff"]*(cell-25))
    a["dc"] = dc
    a["forecast"] = rng.normal(0, p["forecast_sigma"], n)
    return idx, a, supplied


def _finance(p, size, ledger, price=1., tariff=1., cost_factor=1.):
    pv, cap, power = size
    cells = cap*p["battery_NOK_kWh"]*cost_factor
    storage = cells + power*p["power_NOK_kW"]
    cost = storage + pv*p["pv_NOK_kWp"]
    soh, lc, energy = 1., storage, 0.
    cash, health, replacements = [-cost], [1.], []
    for year, row in enumerate(ledger, 1):
        net = (row["spot_value"]*price + row["fees"] + row["peak_value"]*tariff
               - cost*p["opex_fraction"])
        soh = row["end_health"]
        expense = 0.
        if soh <= p["replace_soh"] and year < p["life_years"]:
            expense = cells*p["replacement_fraction"]
            replacements.append(year)
            soh = 1.
        health.append(soh)
        cash.append(net-expense)
        discount = (1+p["discount"])**year
        lc += (storage*p["opex_fraction"] + expense + row["forgone"]*price)/discount
        energy += row["shifted"]/discount
    flows = np.array(cash)
    t = np.arange(len(flows))
    def npv(rate):
        return float(sum(flows/(1+rate)**t))
    cumulative = np.cumsum(flows/(1+p["discount"])**t)
    payback = next((i for i in range(len(flows)) if min(cumulative[i:]) >= 0), None)
    signs = np.sign(flows[flows != 0])
    irr = None
    lo, hi = -.99, 100.
    if np.count_nonzero(np.diff(signs)) == 1 and npv(lo) >= 0 >= npv(hi):
        for _ in range(70):
            mid = (lo+hi)/2
            if npv(mid) >= 0:
                lo = mid
            else:
                hi = mid
        irr = 100*mid
    return dict(npv=float(cumulative[-1]), irr_pct=irr, discounted_payback_year=payback,
                lcos_NOK_kWh=lc/energy if energy else None, capex=cost,
                health=health, cash=cash, replacement_years=replacements)


def _year(p, size, idx, a, detail=False):
    kwp, capacity, power = size
    load, spot = a["load_kw"], a["spot"]
    dc = a["dc"]*kwp
    pv = np.minimum(p["ac_kW"], dc*p["inverter_eff"]*np.clip(.93+.07*dc/p["ac_kW"], .93, 1))
    direct = np.minimum(load, pv)
    surplus = pv-direct
    residual = load-direct
    usable = capacity*min(1-p["reserve"], p["DoD"])
    limit = min(power, capacity*p["C_rate"])
    eta = np.clip(p["eta"]-.002*abs(a["temp_c"]-20), .4, 1.)
    charge, discharge, soc = np.zeros((3, len(idx)))
    state = 0.
    for i, error in enumerate(a["forecast"]):
        request = min(limit, abs(residual[i]-surplus[i])*max(0., 1+error))
        if surplus[i] > 0:
            charge[i] = min(request, surplus[i], (usable-state)/eta[i])
            state += charge[i]*eta[i]
        else:
            discharge[i] = min(request, residual[i], state*eta[i])
            state -= discharge[i]/eta[i]
        state = max(0., min(usable, state))
        soc[i] = state + capacity-usable
    imported, exported = residual-discharge, surplus-charge
    if not np.allclose(pv+imported+discharge, load+charge+exported):
        raise ArithmeticError("AC balance failure")
    periods = [idx.month == m for m in range(1, 13)]
    peaks = [float(load[m].max()-imported[m].max()) for m in periods]
    bills = []
    for month, mask in enumerate(periods,1):
        peak_rate = float(a["peak_NOK_kW"][mask][0])
        rate = spot[mask] + a["import_fee"][mask]
        base = load[mask] @ rate + peak_rate*load[mask].max()
        charge_net = imported[mask] @ rate - p["export_factor"]*(exported[mask] @ spot[mask])
        bills.append(dict(month=month, baseline_nok=float(base),
                          project_nok=float(charge_net+peak_rate*imported[mask].max()),
                          peak_NOK_kW=peak_rate))
    peak_value = sum(x*y["peak_NOK_kW"] for x,y in zip(peaks,bills))
    shifted = float(discharge.sum())
    cycles = float((discharge/eta).sum()/capacity)
    spot_value = float(((load-imported+exported*p["export_factor"])*spot).sum())
    fees = float((load-imported) @ a["import_fee"])
    forgone = float((charge*spot).sum()*p["export_factor"])
    row = dict(spot_value=spot_value, fees=fees, peak_value=peak_value, shifted=shifted,
               cycles=cycles, forgone=forgone, capacity=capacity, kwp=kwp)
    if not np.isclose(sum(b["baseline_nok"]-b["project_nok"] for b in bills),
                      spot_value+fees+peak_value, atol=1e-5):
        raise ArithmeticError("Monthly charge reconciliation failed")
    if not detail:
        return row, {}
    r = dict(monthly_bills=bills)
    if "pv_observed_kw" in a:
        error = pv - a["pv_observed_kw"]
        r["pv_comparison"] = dict(mae_kw=float(np.mean(abs(error))),
                                  bias_kw=float(error.mean()), rmse_kw=float(np.sqrt(error @ error/len(idx))))
    r["monthly_peak_reduction_kw"] = peaks
    r["totals"] = dict(pv_kWh=float(pv.sum()), load_kWh=float(load.sum()), cycles=cycles,
                       peak_reduction_kW=float(load.max()-imported.max()),
                       self_consumption=float(1-exported.sum()/pv.sum()) if pv.sum() else None,
                       self_sufficiency=float(1-imported.sum()/load.sum()) if load.sum() else None,
                       energy_value_NOK=spot_value+fees, peak_value_NOK=peak_value)
    r["series"] = {key: np.round(v, 5).tolist() for key, v in dict(
        pv=pv, load=load, imported=imported, exported=exported, direct=direct, charge=charge,
        discharge=discharge, soc=soc, irradiance=a["poa_wm2"], spot=spot).items()}
    r["time"] = idx.strftime("%Y-%m-%d %H:%M %z").tolist()
    return row, r


def _dispatch(p, size, idx, a, detail=False):
    # Paired shocks across designs. Repeat the same reference year, resetting to
    # minimum SOC at each boundary. No terminal credit for residual energy.
    rng = np.random.default_rng(p["seed"]+1001)
    soh, ledger = 1., []
    for year in range(p["life_years"]):
        load, sun = (1.,1.) if year == 0 else np.maximum(0, rng.normal(1, [p["load_sigma"],p["solar_sigma"]]))
        adjusted = dict(a, load_kw=a["load_kw"]*load*(1+p["load_growth"])**year, dc=a["dc"]*sun)
        design = size[0]*(1-p["pv_fade"])**year, size[1]*soh, size[2]
        row, result = _year(p, design, idx, adjusted, detail and not year)
        if year == 0:
            first = result
        soh = max(0., soh - p["calendar_fade"] - row["cycles"]*p["cycle_fade"])
        row.update(end_health=soh, load_multiplier=load, solar_multiplier=sun)
        ledger.append(row)
        if soh <= p["replace_soh"]:
            soh = 1.
    def finance(**kwargs):
        return _finance(p, size, ledger, **kwargs)
    r = finance()
    draws = np.maximum(0, rng.normal(1, [p["price_sigma"],p["tariff_sigma"],p["capex_sigma"]], (200,3)))
    outcomes = [_finance(p,size,ledger,*draw)["npv"] for draw in draws]
    r.update(size=size, npv_quantiles=np.percentile(outcomes,[10,50,90]).tolist())
    if not detail:
        return {k:r[k] for k in ("size","npv","npv_quantiles")}
    r.update(first, annual_ledger=ledger, samples=outcomes)
    r["sensitivity"] = {name:[finance(**{key:x})["npv"] for x in (.8,1.2)]
                        for name,key in (("price","price"),("peak","tariff"),("cell cost","cost_factor"))}
    return r


def run(params: dict) -> dict:
    p = {}
    for key, (default, low, high) in FIELDS.items():
        v = float(params.get(key, default))
        if not low <= v <= high:
            raise ValueError(f"{key} must be within {low} to {high}")
        p[key] = v
    for key in ("year", "seed", "life_years"):
        if not p[key].is_integer():
            raise ValueError(f"{key} must be an integer")
        p[key] = int(p[key])
    csv = params.get("csv", "")
    idx, a, supplied = _inputs(p, csv)
    max_kwp = p["area_m2"]*(1-p["obstruction"])*p["efficiency"]
    def fit(kwp):
        return int(min(max_kwp, kwp)*1000/p["module_W"])*p["module_W"]/1000
    sizes = list(itertools.product(sorted(set([fit(p["kWp"]), fit(.75*p["kWp"])]), reverse=True),
                                   [p["kWh"], .75*p["kWh"]], [p["kW"], .75*p["kW"]]))
    sizes = [size for size in sizes if size[0] > 0]
    if not sizes:
        raise ValueError("Insufficient roof area or requested power for one module")
    r = _dispatch(p, sizes[0], idx, a, True)
    r["surface"] = [_dispatch(p, s, idx, a) for s in sizes]
    r.update(parameters=p, customer_columns=supplied, model="solar-screen-v2",
             source_digest=hashlib.sha256(csv.encode()).hexdigest(),
             evidence="Mixed unverified CSV and assumptions" if supplied else "Synthetic scenario",
             solver="PV self-consumption heuristic, no optimality certificate",
             baseline="Grid only, monthly peak and hourly energy")
    r["audit"] = dict(seed=p["seed"], solver_status=r["solver"], gap=None, violations=[], baseline=r["baseline"], uncertainty="200 joint independent spot, peak rate and cell cost multipliers conditional on one seeded load and generation path", evidence=r["evidence"])
    return r

