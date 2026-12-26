"""Experimental directed winter service lab. Untested, no operational use."""

import math
import random
from heapq import heappop, heappush

POLICIES = ("fixed", "temperature", "preventive", "residual", "forecast", "mpc", "robust", "environment")
DEFAULT = dict(seed=21, hours=24, trucks=4, shift_h=10, hopper_kg=400, brine_l=300,
               width_m=3.5, dose=12, brine_l_kg=0.4, service_kmh=32, travel_kmh=48,
               fuel_l_km=0.42, inventory_kg=6000, inventory_l=3000, reload_min=12,
               plough=1, failure_hour=6, failure_truck=-1, sigma=1, residual=2,
               salt_price=2, litre_price=22, driver_rate=420, brine_price=1,
               bridge=1, tunnel=1, available=1, risk_weight=40, reload_bays=1,
               thermal_capacity_kj=240, albedo=.2, ground_conductance=5,
               dry_mu=.77, ice_penalty=.55, wet_penalty=.14, snow_penalty=.2,
               friction_target=.5, bundle=1)


def number(x, low=0, high=1e5):
    if type(x) not in (float, int) or not low <= x <= high:
        raise ValueError(f"expected numeric input in [{low}, {high}]")
    return x


def demo():
    # 🔴 MANUAL: replace schematic edges with verified directed inventory and restrictions.
    nodes = [[7.11 + i * .024, 62.73 + j * .011 + .003 * math.sin(i)]
             for j in range(2) for i in range(5)]
    pairs = [(i, i+1) for i in range(9) if i != 4] + [(0, 5), (2, 7), (4, 9)]
    edges = []
    for i, (a, b) in enumerate(pairs):
        kind = "bridge" if i == 9 else "tunnel" if i == 6 else "road"
        for u, v in [(a, b), (b, a)] if i != 1 else [(a, b)]:
            edges.append([u, v, 1.3, kind, i in (2, 8)])
    return dict(nodes=nodes, edges=edges, forbidden=[[0, 2]])


def network(g):
    nodes, edges = g["nodes"], g["edges"]
    if not 2 <= len(nodes) <= 120 or not 1 <= len(edges) <= 150:
        raise ValueError("invalid network size")
    for lon, lat in nodes:
        number(lon, -180, 180)
        number(lat, -90, 90)
    adj = [[] for _ in nodes]
    for i, (a, b, km, kind, sensitive) in enumerate(edges):
        for node in (a, b):
            if type(node) is not int or not 0 <= node < len(nodes):
                raise ValueError("invalid node")
        number(km, .001, 1000)
        if kind not in ("bridge", "road", "tunnel") or type(sensitive) is not bool:
            raise ValueError("invalid edge attributes")
        adj[a].append(i)
    forbidden = set()
    for a, b in g.get("forbidden", []):
        for edge in (a, b):
            if type(edge) is not int or not 0 <= edge < len(edges):
                raise ValueError("invalid restriction")
        forbidden.add((a, b))
    return edges, adj, forbidden


def trip(net, target, truck):
    """Shortest legal depot loop containing the target directed service edge."""
    edges, adj, banned = net
    queue = [(0., 0, -1, False, [])]
    seen = set()
    while queue:
        km, node, prev, done, path = heappop(queue)
        if done and node == 0:
            return path
        key = node, prev, done
        if key in seen:
            continue
        seen.add(key)
        for i in adj[node]:
            _, dest, length, kind, _ = edges[i]
            if (prev, i) in banned or not truck.get(kind, True):
                continue
            heappush(queue, (km+length, dest, i, done or i == target, path+[i]))
    return None


def dose(policy, h, state, temp, wet, fc, p, sensitive):
    salt, water, ice, snow = state
    d = p["dose"]
    target = max(0, d-salt)
    if policy == "fixed":
        return d if h % 4 == 0 else 0
    if policy == "temperature":
        return d if temp < 0 else 0
    if policy == "preventive":
        return d if temp <= 2 and wet and h % 3 == 0 else 0
    if policy == "residual":
        return target if temp <= 0 and wet else 0
    if policy == "forecast":
        return target if min(fc) < 0 and wet else 0
    # Enumerate a three-step policy tree. Share the first action across forecast
    # paths and allow recourse later. Only the first action is dispatched.
    limit = d*.25 if sensitive and policy == "environment" else d
    choices = (0., limit/2, limit)
    offsets = (-1.65*p["sigma"], 0., 1.65*p["sigma"]) if policy == "robust" else (0.,)
    def path_cost(first, offset):
        def step(k, inventory, action):
            cold = max(0., -fc[k]-offset)
            burden = cold*(water+ice+snow+.4*wet)
            deficit = max(0., burden-.06*(inventory+action))
            immediate = action + p["risk_weight"]*deficit
            if k == len(fc)-1:
                return immediate
            retained = .85*(inventory+action)
            return immediate + min(step(k+1, retained, a) for a in choices)
        return step(0, salt, first)
    return min(choices, key=lambda x: max(path_cost(x, z) for z in offsets))


def surface(state, t, precip, wind, solar, traffic, added, plough):
    salt, water, ice, snow = state
    snow += precip if t < 0 else 0
    if plough:
        snow *= .2
    melt = min(snow, max(0, .15*t + solar*.0006))
    snow -= melt
    liquid = water + ice + melt + (precip if t >= 0 else 0)
    salt += added
    wet = liquid if t >= 0 else min(liquid, .06*salt/-t)
    runoff = max(0, wet-.7)
    water = max(0, wet-runoff-.003*wind-.0001*solar)
    washed = salt*runoff/wet if wet else 0
    remaining = (salt-washed)*math.exp(-traffic*.0004)
    return (remaining, water, liquid-wet, snow), washed


def run(params):
    p = {k: number(params.get(k, v), -1 if k == "failure_truck" else 0)
         for k, v in DEFAULT.items()}
    for k in ("hours", "trucks", "seed", "failure_truck", "failure_hour"):
        if type(p[k]) is not int:
            raise ValueError(k)
    if not 1 <= p["hours"] <= 72 or not 1 <= p["trucks"] <= 20:
        raise ValueError("hours 1..72, trucks 1..20")
    g = params.get("network", demo())
    net = network(g)
    edges = net[0]
    fleet = []
    overrides = params.get("vehicles", [])
    for i in range(p["trucks"]):
        v = p.copy()
        for key, x in (overrides[i] if i < len(overrides) else {}).items():
            if key not in p:
                raise ValueError(key)
            v[key] = number(x)
        for k in ("width_m", "service_kmh", "travel_kmh"):
            number(v[k], .1, 200)
        fleet.append(v)
    cache = {}
    rng = random.Random(p["seed"])
    weather = params.get("weather")
    if weather is None:
        weather = [[3*math.cos(h*math.pi/12), .6 if 4 <= h%24 <= 15 else 0,
                    4+rng.random()*3, max(0, -150*math.cos(h*math.pi/12)), 80+30*(h%12)]
                   for h in range(p["hours"])]
    if len(weather) != p["hours"]:
        raise ValueError("one weather row per hour")
    for air, mm, wind, sun, traffic in weather:
        number(air, -80, 60)
        for x in (mm, wind, sun, traffic):
            number(x)
    forecasts = [[weather[min(h+k, len(weather)-1)][0]+rng.gauss(0, p["sigma"])
                  for k in range(3)] for h in range(len(weather))]

    if type(p["reload_bays"]) is not int or not 1 <= p["reload_bays"] <= 20:
        raise ValueError("Use 1–20 depot bays")
    number(p["thermal_capacity_kj"], 1)
    for k in ("dry_mu","ice_penalty","wet_penalty","snow_penalty","friction_target","albedo"):
        number(p[k], 0, 1)
    relief = params.get("relief_hours", [])
    if any(type(h) is not int or not 0 < h < p["hours"] for h in relief):
        raise ValueError("Relief requires whole hours inside the replay")
    # 🔴 MANUAL: approved probes keyed by [hour, edge, surface °C, observed friction].
    # Use temperature as forcing. Friction is held out for error estimation.
    probes = {}
    for h,i,temp,obs in params.get("probes", []):
        if type(h) is not int or type(i) is not int or not (0 <= h < p["hours"] and 0 <= i < len(edges)) or (h,i) in probes:
            raise ValueError("Invalid or duplicate probe")
        probes[h,i] = number(temp,-80,80), number(obs,0,1.5)

    def simulate(policy, failure):
        states = [(p["residual"], 0., 0., 0.) for _ in edges]
        rows, jobs, violations = [], [], []
        work = [0.] * len(fleet)
        duty = work.copy()
        prior = [weather[0][0]] * len(edges)
        errors = []
        stock, tank = p["inventory_kg"], p["inventory_l"]
        loads = [[0., 0.] for _ in fleet]
        risk = kg = fuel = sensitive_loss = litres = 0.
        for h, (air, mm, wind, sun, traffic) in enumerate(weather):
            clock = [0.] * len(fleet)
            bays = [0.] * p["reload_bays"]
            if h in relief:
                duty = clock.copy()
            # Implicit one-node thermal slab. Deep boundary is initial air temperature.
            forcing, pending, served = {}, {}, {}
            for i, (_, _, km, kind, protected) in enumerate(edges):
                _, _, km, kind, protected = edges[i]
                convection = 6 + 3*wind
                ground = 0 if kind == "bridge" else p["ground_conductance"]
                radiation = 0 if kind == "tunnel" else sun*(1-p["albedo"])-35
                inertia = p["thermal_capacity_kj"]/3.6
                thermal = (prior[i]*inertia + air*convection + weather[0][0]*ground + radiation)/(inertia+convection+ground)
                t = probes.get((h,i), (thermal,None))[0]
                prior[i] = t
                rain = 0 if kind == "tunnel" else mm
                wet = bool(rain or sum(states[i][1:]))
                fc = [x+t-air for x in forecasts[h]]
                request = dose(policy, h, states[i], t, wet, fc, p, protected)
                forcing[i] = t, rain, fc, request, thermal
                if request or states[i][3] > .5:
                    pending[i] = request
            for i in sorted(range(len(edges)), key=lambda j: -sum(states[j][2:])):
                _, _, km, kind, protected = edges[i]
                t, rain, fc, request, thermal = forcing[i]
                options = []
                if i in pending:
                    for j, v in enumerate(fleet):
                        if not v["available"] or (j == failure and h >= p["failure_hour"]):
                            continue
                        key = (i, bool(v["bridge"]), bool(v["tunnel"]))
                        if key not in cache:
                            cache[key] = trip(net, i, v)
                        path = cache[key]
                        if not path or (not request and not v["plough"]):
                            continue
                        left, fluid = loads[j]
                        length = sum(edges[e][2] for e in path)
                        bay = min(range(len(bays)), key=bays.__getitem__)
                        service = {}
                        # Opportunistically treat other pending edges on the legal loop.
                        # Keep the last feasible bundle so extra jobs cannot drop the target.
                        for e in dict.fromkeys([i] + (path if p["bundle"] else [])):
                            if e not in pending or (not pending[e] and not v["plough"]):
                                continue
                            if pending[e] and not v["dose"]:
                                continue
                            trial = {**service, e:min(v["dose"], pending[e])}
                            mass = sum(edges[k][2]*v["width_m"]*x for k,x in trial.items())
                            brine = mass*v["brine_l_kg"]
                            reload = left < mass or fluid < brine
                            fill = min(stock, v["hopper_kg"]-left) if reload else 0
                            pump = min(tank, v["brine_l"]-fluid) if reload and brine else 0
                            if mass > left+fill or brine > fluid+pump:
                                if e == i:
                                    break
                                continue
                            queue = max(0., bays[bay]-clock[j]) if reload else 0
                            wait = queue + (v["reload_min"] if reload else 0)
                            treated = sum(edges[k][2] for k in trial)
                            dt = wait+60*(treated/v["service_kmh"]+(length-treated)/v["travel_kmh"])
                            if clock[j]+dt <= 60 and duty[j]+dt <= v["shift_h"]*60:
                                service = trial
                                options.append((-len(service),clock[j]+dt,j,path,dt,wait,mass,brine,fill,pump,length,bay,queue,service))
                            elif e == i:
                                break
                    if not options:
                        pending.pop(i)
                        violations.append([h, i, "No available legal trip within hour, inventory and shift"])
                added, plough = 0., False
                if options:
                    _, end, j, path, dt, wait, mass, brine, fill, pump, length, bay, queue, service = min(options, key=lambda a:a[:3])
                    if wait:
                        bays[bay] = clock[j]+wait
                    duty[j] += dt
                    v = fleet[j]
                    stock -= fill
                    tank -= pump
                    loads[j] = [loads[j][0]+fill-mass, loads[j][1]+pump-brine]
                    work[j] += dt
                    kg += mass
                    litres += brine
                    fuel += length*v["fuel_l_km"]
                    for e,x in service.items():
                        pending.pop(e)
                        served[e] = x, bool(v["plough"]), v["width_m"]
                    jobs.append(dict(hour=h, truck=j, edge=i, path=path, start=clock[j], end=end,
                                     reload=wait, queue_min=queue, bay=bay if wait else None,
                                     serviced=list(service), salt_kg=mass, duty_min=duty[j], hopper=loads[j][0], brine=loads[j][1], km=length))
                    clock[j] = end
                added, plough, width = served.get(i,(0.,False,p["width_m"]))
                states[i], washed = surface(states[i], t, rain, wind, 0 if kind == "tunnel" else sun, traffic, added, plough)
                salt, water, ice, snow = states[i]
                cover = min(1, ice/.5)
                mu = max(0., p["dry_mu"]-p["ice_penalty"]*cover-p["wet_penalty"]*water-p["snow_penalty"]*min(1, snow))
                if (h,i) in probes:
                    errors.append(abs(mu-probes[h,i][1]))
                risk += traffic*km*max(0, p["friction_target"]-mu)
                loss = washed*km*width
                sensitive_loss += loss if protected else 0
                probability = sum(x < -.06*salt/max(.01, water) for x in fc)/3 if water else 0
                rows.append(dict(hour=h, edge=i, surface_c=t, thermal_c=thermal, probe=int((h,i) in probes), air_c=air, dew_proxy_c=air-2,
                                 water_mm=water, salt_g_m2=salt, ice_pct=100*cover, snow_mm=snow,
                                 friction=mu, traffic=traffic, solar=sun, wind=wind, precipitation=rain,
                                 refreeze_proxy_pct=100*probability, request=request, applied=added,
                                 runoff_kg=loss, forecast_c=fc[1], forecast_band=1.96*p["sigma"]))
        cost = (kg*p["salt_price"]+litres*p["brine_price"]+fuel*p["litre_price"]
                +sum(work)/60*p["driver_rate"])
        return dict(policy=policy, salt_kg=kg, risk=risk, hours=sum(work)/60, nok=cost,
                    sensitive_kg=sensitive_loss, fuel_l=fuel, missed=len(violations),
                    queue_min=sum(j["queue_min"] for j in jobs), probe_count=len(errors),
                    friction_mae=sum(errors)/len(errors) if errors else None,
                    jobs=jobs, rows=rows, violations=violations)
    runs = [simulate(policy, p["failure_truck"]) for policy in POLICIES]
    if p["failure_truck"] >= p["trucks"]:
        raise ValueError("Select an existing truck, indexed from zero")
    for r in runs:
        reference = simulate(r["policy"], -1) if p["failure_truck"] >= 0 else r
        r["failure_delta"] = {k: r[k]-reference[k] for k in ("risk","hours","salt_kg","missed","nok")}
        r["uninterrupted"] = {k: reference[k] for k in r["failure_delta"]}
    for r in runs:
        keys = ("risk", "nok", "salt_kg")
        r["frontier"] = r["missed"] == 0 and not any(s["missed"] == 0 and all(s[k] <= r[k] for k in keys) and
                                any(s[k] < r[k] for k in keys) for s in runs)
    return dict(config=p, network=g, weather=weather, fleet=fleet, runs=runs,
                audit=dict(seed=p["seed"], solver_status="greedy directed depot trips", gap=None,
                           violations=sum(r["missed"] for r in runs), baseline="fixed",
                           uncertainty="Gaussian forecast scenario", evidence="uncalibrated"),
                evidence="Uncalibrated scenario • supplied inputs unverified • no operational clearance")

