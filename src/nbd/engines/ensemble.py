"""Monte Carlo comparison of decisions under uncertainty, with common random numbers.

Pattern taken from offshore_simulations (offsim.montecarlo.ensemble): every option sees the SAME
scenarios (weather years, demand draws, seeds), so differences between options are paired and the
confidence intervals are tight. Use it whenever a company asks "which choice is better?".

    ens = run_ensemble(options={"reinforce": f1, "battery": f2}, scenarios=draws)
    ens.summary()            # mean, p10, p50, p90 per option and KPI
    ens.compare("battery", "reinforce", "total_cost")   # paired diff + bootstrap 95 % CI
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd

Option = Callable[[dict[str, Any]], dict[str, float]]


@dataclass
class Comparison:
    a: str
    b: str
    kpi: str
    mean_diff: float
    ci_low: float
    ci_high: float
    p_a_better: float      # share of scenarios where a < b (lower is better)

    def text(self) -> str:
        return (f"{self.a} - {self.b} on {self.kpi}: {self.mean_diff:,.1f} "
                f"[95 % CI {self.ci_low:,.1f} .. {self.ci_high:,.1f}], {self.a} lower in {self.p_a_better:.0%} of scenarios")


@dataclass
class Ensemble:
    runs: pd.DataFrame       # one row per (option, scenario), KPI columns

    def summary(self) -> pd.DataFrame:
        kpis = [c for c in self.runs.columns if c not in ("option", "scenario")]
        g = self.runs.groupby("option")[kpis]
        out = pd.concat({"mean": g.mean(), "p10": g.quantile(0.1), "p50": g.median(), "p90": g.quantile(0.9)}, axis=1)
        return out.swaplevel(axis=1).sort_index(axis=1)

    def compare(self, a: str, b: str, kpi: str, n_boot: int = 2000, seed: int = 0) -> Comparison:
        wide = self.runs.pivot(index="scenario", columns="option", values=kpi)
        d = (wide[a] - wide[b]).to_numpy()
        rng = np.random.default_rng(seed)
        boots = rng.choice(d, (n_boot, len(d)), replace=True).mean(axis=1)
        return Comparison(a, b, kpi, float(d.mean()), float(np.quantile(boots, 0.025)),
                          float(np.quantile(boots, 0.975)), float((d < 0).mean()))


def run_ensemble(options: dict[str, Option], scenarios: list[dict[str, Any]]) -> Ensemble:
    rows = []
    for name, fn in options.items():
        for i, sc in enumerate(scenarios):
            rows.append({"option": name, "scenario": i, **fn(sc)})
    return Ensemble(pd.DataFrame(rows))
