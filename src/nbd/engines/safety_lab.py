"""Experimental annual safety portfolio. Seeded scenario or externally curated inventory."""
import numpy as np
from scipy.optimize import minimize, milp, LinearConstraint, Bounds
from scipy.spatial.distance import cdist
from scipy.special import gammaln

# 🔴 MANUAL: supply complete audited NVDB inventory, annual counts and validated treatment priors.
def inventory(rng, n=42):
    rows = []
    for i in range(n):
        aadt = int(rng.integers(800, 16000))
        length = float(rng.uniform(.3, 3))
        speed = int(rng.choice([40, 60, 80]))
        rate = length * aadt * 365e-6 * rng.gamma(2, .09) * (speed / 60)
        counts = rng.poisson(rate, 5)
        rows.append(dict(id=f"S{i+1}", x=i % 7, y=i // 7, aadt=aadt, km=length,
                         speed=speed, crashes=counts.tolist(),
                         serious=rng.binomial(counts, .12).tolist(),
                         cost=float(rng.uniform(1, 7))))
    return rows


def fit(X, exposure, counts, nb):
    """NB2 log link with log million vehicle km as offset. Poisson is the control."""
    def loss(theta):
        mu = np.exp(X @ theta[:2]) * exposure
        if not nb:
            return float(np.sum(mu - counts * np.log(mu)))
        k = np.exp(theta[2])
        return -float(np.sum(gammaln(counts + k) - gammaln(k)
                             + k * np.log(k / (k + mu)) + counts * np.log(mu / (mu + k))))
    opt = minimize(loss, np.zeros(3 if nb else 2), bounds=[(-12, 12), (-4, 4)] + ([(-5, 8)] if nb else []))
    if not opt.success:
        raise ValueError("Risk regression failed to converge")
    return np.exp(X @ opt.x[:2]) * exposure, float(np.exp(opt.x[-1])) if nb else None


def run(params: dict) -> dict:
    rng = np.random.default_rng(int(params.get("seed", 52)))
    supplied = "inventory" in params
    rows = params["inventory"] if supplied else inventory(rng)
    if not 4 <= len(rows) <= 500 or len({str(r["id"]) for r in rows}) != len(rows):
        raise ValueError("Supply 4–500 unique segments")
    def col(key):
        x = np.asarray([r[key] for r in rows], float)
        if not np.isfinite(x).all():
            raise ValueError(key)
        return x
    crashes, serious = col("crashes"), col("serious")
    if (crashes.ndim != 2 or crashes.shape[1] < 3 or crashes.shape != serious.shape
            or (serious < 0).any() or (serious > crashes).any()
            or (crashes % 1).any() or (serious % 1).any()):
        raise ValueError("Provide matching annual counts including zeros")
    exposure = col("aadt") * col("km") * 365e-6
    cost = col("cost")
    budget = float(params.get("budget", 60))
    weight = float(params.get("severity", 4))
    if min(col("aadt").min(), col("km").min(), cost.min(), col("speed").min()) <= 0 or not (
            0 <= budget <= 1e5 and 1 <= weight <= 50):
        raise ValueError("Invalid exposure, budget or severity weight")
    X = np.column_stack([np.ones(len(rows)), (col("speed") - 60) / 20])
    years = crashes.shape[1] - 1
    train = crashes[:, :-1].sum(axis=1)
    actual = crashes[:, -1]
    # Last year's traffic is used only to scale predictions, never to estimate coefficients.
    traffic = np.asarray([r.get("annual_aadt", [r["aadt"]] * (years + 1)) for r in rows], float)
    if traffic.shape != crashes.shape or not np.isfinite(traffic).all() or traffic.min() <= 0:
        raise ValueError("Provide positive annual_aadt aligned to crashes")
    exposure = traffic * col("km")[:, None] * 365e-6
    train_exposure = exposure[:, :-1].sum(axis=1)
    ratio = exposure[:, -1] / train_exposure
    predicted, k = fit(X, train_exposure, train, True)
    control, _ = fit(X, train_exposure, train, False)
    # Gamma random intercept around fitted NB mean, conditioning only on training years.
    shape, rate = k + train, (k + predicted) / (predicted * ratio)
    annual = rng.gamma(shape, 1 / rate, (1000, len(rows)))
    future = rng.poisson(annual)
    severe = serious[:, :-1].sum(axis=1)
    fraction = rng.beta(1 + severe, 1 + train - severe, annual.shape)
    burden = annual * (1 + (weight - 1) * fraction)
    residual = actual - shape / rate
    xy = np.column_stack([col("x"), col("y")])
    distances = cdist(xy, xy)
    np.fill_diagonal(distances, np.inf)
    neighbours = distances.argsort(axis=1)[:, :3]
    z = residual - residual.mean()
    moran = float(z @ z[neighbours].mean(axis=1) / (z @ z)) if z @ z > 0 else None
    # Shared treatment effects per draw retain uncertainty across sites.
    priors = params.get("measures", [["Barrier", 3, 9, 1], ["Markings", 2, 12, .55]])
    if not 1 <= len(priors) <= 8:
        raise ValueError("Supply 1–8 treatment definitions")
    effects, costs, names = [], [], []
    for name, a, b, factor in priors:
        if not all(np.isfinite(v) and v > 0 for v in (a, b, factor)):
            raise ValueError("Positive beta shapes and cost multipliers required")
        effects.append(rng.beta(a, b, (len(annual), 1)) * burden)
        costs.append(cost * factor)
        names.append(str(name))
    benefits = np.stack(effects, axis=2)
    prices = np.stack(costs, axis=1)
    means = benefits.mean(axis=0)
    m = len(names)
    if len(set(names)) != len(names):
        raise ValueError("Measure names must be unique")
    # 🔴 MANUAL: supply reviewed applicability lists. Omitted means assumed eligible.
    allowed = np.ones(prices.shape, dtype=bool)
    for i, row in enumerate(rows):
        rules = row.get("eligible", names)
        if not isinstance(rules, list) or any(name not in names for name in rules):
            raise ValueError("eligible must be a list of known measures")
        allowed[i] = [name in rules for name in names]
    downside_weight = float(params.get("downside_weight", 0))
    if not 0 <= downside_weight <= 1:
        raise ValueError("Downside weight must be a fraction")
    # Additive segment quantiles are a conservative ranking score, not portfolio VaR.
    utility = (1-downside_weight)*means + downside_weight*np.quantile(benefits, .05, axis=0)
    res = milp(-utility.ravel(), integrality=1, bounds=Bounds(0, allowed.ravel().astype(float)),
               constraints=[LinearConstraint(prices.ravel(), ub=budget),
                            LinearConstraint(np.repeat(np.eye(len(rows)), m, axis=1), ub=1)],
               options={"time_limit": 3.0})
    if res.x is None:
        raise ValueError("No feasible portfolio returned")
    chosen = res.x.reshape(prices.shape) > .5
    spend = float(prices[chosen].sum())
    if (chosen & ~allowed).any() or spend > budget + 1e-6 or (chosen.sum(axis=1) > 1).any():
        raise ValueError("Rejected infeasible portfolio")
    total = benefits[:, chosen].sum(axis=1)
    def interval(a):
        return np.quantile(a, [.05, .5, .95]).tolist()
    segments = []
    for i, row in enumerate(rows):
        j = int(chosen[i].argmax() if chosen[i].any() else np.where(allowed[i], means[i] / prices[i], -1).argmax())
        eligible = bool(allowed[i].any())
        segments.append(dict(id=str(row["id"]), x=float(xy[i, 0]), y=float(xy[i, 1]),
                             observed=int(actual[i]), serious=int(serious[i, -1]),
                             annual=float(shape[i]/rate[i]), risk=interval(annual[:, i]),
                             predictive=interval(future[:, i]), residual=float(residual[i]),
                             eligible=eligible, measure=names[j] if eligible else "No eligible measure", funded=bool(chosen[i, j]), cost=float(prices[i, j]) if eligible else None,
                             benefit=float(means[i, j]) if eligible else None, per_mnok=float(means[i, j]/prices[i, j]) if eligible else None))
    lo, hi = np.quantile(future, [.05, .95], axis=0)
    calibration = {}
    for region in sorted({str(r.get("region", "all")) for r in rows}):
        mask = np.array([str(r.get("region", "all")) == region for r in rows])
        calibration[region] = dict(n=int(mask.sum()), bias=float(residual[mask].mean()),
                                   coverage=float(((actual >= lo) & (actual <= hi))[mask].mean()))
    return dict(calibration=calibration, assumed_eligibility=sum("eligible" not in r for r in rows), downside_weight=downside_weight, evidence="Unverified inventory + modelled effects" if supplied else "Synthetic grid + assumed effects",
                inputs=rows, measures=priors, segments=segments, spend=spend, budget=budget,
                weighted_benefit=interval(total), moran=moran, nb_shape=k,
                mae={name: float(np.abs(actual - y).mean()) for name, y in
                     [("Poisson", control * ratio), ("NB", predicted * ratio), ("EB", shape / rate)]},
                audit=dict(seed=int(params.get("seed",52)), solver_status=res.message, gap=res.mip_gap,
                           violations=[], baseline="No treatment, zero avoided burden",
                           uncertainty="Conditional P05/P50/P95, 1000 draws",
                           evidence="Unverified inventory" if supplied else "Synthetic"))


