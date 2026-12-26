"""FUSen: less waste and better installation flow, with workers in the design.

This is a separate FUSen decision from battery sizing. It joins five inputs:
site records, site waste streams, a task-level movement sample (tier 2), a
double-coded reliability check and a sensor validation check (tier 3). All inputs are
seeded synthetic method data until FUSen provides site records and video.

The optimiser picks a small portfolio of measures under a budget. A team
gain-share pays only when the quality guardrail holds. The model does not
assume that a bonus changes behaviour; that needs a controlled pilot.
"""

from __future__ import annotations

import heapq
import warnings

import numpy as np
import pandas as pd

from ..connectors import synthetic as syn
from ..core import Result
from ..engines.motion import codebook, motion_metrics, reliability, sensor_agreement
from ..engines.optimise import knapsack_select
from ..provenance import data_input, input_label

MEASURE_SPECS = (
    # id, label, cost_nok, waste_kg_share, rework_share, motion_waste_reduction, awkward_reduction, ftr_gain_pp
    ("precut_kit", "Pre-cut rail and cable kits", 18000.0, 0.22, 0.08, 0.05, 0.00, 1.5),
    ("staging_layout", "Point-of-use staging and trolley", 12000.0, 0.12, 0.05, 0.10, 0.10, 1.0),
    ("standard_work", "Standard work and two-person lifts", 10000.0, 0.06, 0.20, 0.18, 0.30, 3.0),
    ("debrief_loop", "Post-task debrief and suggestion log", 6000.0, 0.05, 0.15, 0.06, 0.00, 1.5),
    ("quality_checklist", "Photo checklist and torque sign-off", 8000.0, 0.08, 0.22, 0.00, 0.00, 3.5),
)


def _portfolio(n_sites: int = 6, seed: int = 41) -> tuple[pd.DataFrame, pd.DataFrame]:
    sites = syn.install_sites(n=n_sites, seed=seed)
    waste = syn.install_waste_streams(sites, seed=seed + 1)
    return sites, waste


def _measure_table(sites: pd.DataFrame, waste: pd.DataFrame,
                   labour_rate_nok_per_h: float = 650.0) -> pd.DataFrame:
    baseline_waste_nok = float(waste["nok"].sum())
    baseline_rework_h = float((sites["install_hours"] * sites["rework_pct"] / 100.0).sum())
    baseline_rework_cost = baseline_rework_h * labour_rate_nok_per_h
    rows = []
    for key, label, cost, waste_share, rework_share, motion_red, awkward_red, ftr_gain in MEASURE_SPECS:
        waste_saved = baseline_waste_nok * waste_share
        rework_saved = baseline_rework_cost * rework_share
        rows.append({
            "measure": key, "label": label, "cost_nok": cost,
            "waste_kg_share": waste_share, "waste_nok_saved": round(waste_saved, 2),
            "rework_share": rework_share, "rework_nok_saved": round(rework_saved, 2),
            "saving_nok": round(waste_saved + rework_saved, 2),
            "motion_waste_reduction": motion_red, "awkward_reduction": awkward_red,
            "ftr_gain_pp": ftr_gain,
        })
    return pd.DataFrame(rows)


class _InstallationMetrics(dict):
    """Keep indexed access for old notebooks without exporting a false field claim."""

    def __missing__(self, key):
        if key == "verified_saving_nok":
            warnings.warn("Use modelled_saving_nok. No savings have been field verified.",
                          DeprecationWarning, stacklevel=2)
            return self["modelled_saving_nok"]
        raise KeyError(key)


def simulate_installation(panel_minutes, crews: int, hoist_cycle_min: float,
                          panels_per_lift: int) -> pd.DataFrame:
    """FIFO discrete events. Each crew requests its next lift after finishing a batch."""
    for count in (crews, panels_per_lift):
        if isinstance(count, bool) or not isinstance(count, (int, np.integer)) or count < 1:
            raise ValueError("crews and panels_per_lift must be positive integers")
    durations = np.asarray(panel_minutes, dtype=float)
    if (durations.ndim != 1 or not durations.size or not np.isfinite(durations).all()
            or (durations <= 0).any() or not np.isfinite(hoist_cycle_min) or hoist_cycle_min <= 0):
        raise ValueError("positive finite panel and hoist durations required")
    ready = [(0.0, crew) for crew in range(1, min(crews, len(durations)) + 1)]
    hoist_free = 0.0
    events = []
    for i in range(0, len(durations), panels_per_lift):
        batch = durations[i:i + panels_per_lift]
        request, crew = heapq.heappop(ready)
        start = max(request, hoist_free)
        hoist_free = start + hoist_cycle_min
        done = hoist_free + float(batch.sum())
        events.append((crew, len(batch), request, start, hoist_free, done, start - request))
        heapq.heappush(ready, (done, crew))
    return pd.DataFrame(events, columns=["crew", "panels", "request_min", "lift_start_min",
                                        "install_start_min", "finish_min", "queue_min"])


def run(n_sites: int = 6, budget_nok: float = 25000.0, incentive_share: float = 0.20,
        rework_guardrail_pct: float = 3.5, labour_rate_nok_per_h: float = 650.0,
        n_installers: int = 8, seed: int = 41, hoist_cycle_min: float = 2.0,
        panels_per_lift: int = 2) -> Result:
    if not (0.0 <= incentive_share <= 1.0):
        raise ValueError("incentive_share must be between 0 and 1")
    if not isinstance(n_installers, (int, np.integer)) or n_installers < 2:
        raise ValueError("at least two installers required")
    if budget_nok < 0:
        raise ValueError("budget_nok must be non-negative")

    sites, waste = _portfolio(n_sites, seed)
    total_kwp = float(sites["kwp"].sum())
    baseline_waste_kg = float(waste["kg"].sum())
    baseline_waste_nok = float(waste["nok"].sum())
    baseline_rework_h = float((sites["install_hours"] * sites["rework_pct"] / 100.0).sum())
    baseline_rework_pct = float(np.average(sites["rework_pct"], weights=sites["install_hours"]))
    baseline_ftr = float(np.average(sites["first_time_right_pct"], weights=sites["kwp"]))

    measures = _measure_table(sites, waste, labour_rate_nok_per_h)
    pick = knapsack_select(measures["saving_nok"].to_numpy(float),
                           measures["cost_nok"].to_numpy(float), budget_nok)
    measures["selected"] = pick
    chosen = measures[measures["selected"]]

    intervention_cost = float(chosen["cost_nok"].sum())
    waste_share_sum = float(chosen["waste_kg_share"].sum())
    rework_share_sum = min(0.65, float(chosen["rework_share"].sum()))
    motion_reduction = min(0.60, float(chosen["motion_waste_reduction"].sum()))
    awkward_reduction = min(0.50, float(chosen["awkward_reduction"].sum()))
    ftr_gain = float(chosen["ftr_gain_pp"].sum())

    waste_kg_after = baseline_waste_kg * (1.0 - waste_share_sum)
    waste_nok_after = baseline_waste_nok * (1.0 - waste_share_sum)
    rework_pct_after = baseline_rework_pct * (1.0 - rework_share_sum)
    rework_hours_saved = baseline_rework_h * rework_share_sum
    modelled_saving = baseline_waste_nok - waste_nok_after + rework_hours_saved * labour_rate_nok_per_h
    ftr_after = min(99.5, baseline_ftr + ftr_gain)
    quality_gate_passed = bool(measures["selected"].any() and rework_pct_after <= rework_guardrail_pct)
    worker_bonus = modelled_saving * incentive_share if quality_gate_passed else 0.0
    net_benefit = modelled_saving - intervention_cost - worker_bonus

    ratings = syn.install_motion_ratings(n_cycles=max(12, n_sites * 4), seed=seed + 2)
    rater_a = ratings[ratings["rater"] == "A"]
    motion_before = motion_metrics(rater_a)
    rel = reliability(ratings)
    human_travel = rater_a.groupby("cycle_id")["hand_travel_m"].sum()
    sensor_travel = rater_a.groupby("cycle_id")["sensor_travel_m"].sum()
    sensor = sensor_agreement(human_travel.to_numpy(float), sensor_travel.to_numpy(float))
    motion_after = motion_before["motion_waste_share"] * (1.0 - motion_reduction)
    dose_after = motion_before["handling_dose_per_panel"] * (1.0 - awkward_reduction)
    hand_travel_after = motion_before["hand_travel_m_per_panel"] * (1.0 - 0.10 * (motion_reduction / 0.39))

    # Replay the same panel sequence in both arms. Reduce only the observed waste time.
    cycles = rater_a.groupby("cycle_id")["duration_s"].sum() / 60.0
    waste_codes = codebook().query("category == 'waste'")["code"]
    wasted = (rater_a[rater_a["code"].isin(waste_codes)]
              .groupby("cycle_id")["duration_s"].sum().reindex(cycles.index, fill_value=0) / 60.0)
    crews = n_installers // 2
    before = simulate_installation(cycles, crews, hoist_cycle_min, panels_per_lift)
    after = simulate_installation(cycles - wasted * motion_reduction, crews, hoist_cycle_min, panels_per_lift)

    data_inputs = [
        data_input("sites", "Installation sites", "synthetic",
                   "seeded synthetic rooftop sites (roof, access, kWp, crew, rework)", len(sites),
                   "no FUSen work orders or crew records are connected"),
        data_input("waste", "Waste streams", "synthetic",
                   "seeded synthetic waste kg and NOK per site, stream and cause", len(waste),
                   "no waste weigh-in records are connected"),
        data_input("motion", "Coded movement sample", "synthetic",
                   "seeded two-rater movement sample for tier 2 task coding", len(ratings),
                   "no video or live motion capture; rater B differs on about 6 % of codes"),
        data_input("sensor", "Sensor travel estimate", "synthetic",
                   "seeded pose or IMU proxy on the same cycles for tier 3 validation", len(rater_a),
                   "no camera or IMU data collected; use only as a validation demo"),
        data_input("rates", "Cost and rate assumptions", "synthetic",
                   "seeded measure costs, labour rate and gain-share terms", len(MEASURE_SPECS),
                   "costs and effect sizes are scenario assumptions, not FUSen estimates"),
    ]
    table = measures.copy()
    table["saving_nok"] = table["saving_nok"].round(2)

    return Result(
        company="Solenergi FUSen (installation)",
        problem="Cut installation waste and handling load without gaming quality or shifting risk to workers",
        approach=[
            "Baseline: current installation practice: synthetic site waste streams and a task-level movement sample",
            "Simulate: measure, weigh and double-code waste and movement; model a standard-work and debrief loop scenario",
            "Optimise: HiGHS knapsack picks measures under budget; team gain-share pays only when the quality guardrail holds",
        ],
        kpis=_InstallationMetrics({
            "modelled_saving_nok": modelled_saving,
            "field_verified": 0,
            "simulated_panels": len(cycles),
            "install_crews": crews,
            "cycle_makespan_before_min": float(before["finish_min"].max()),
            "cycle_makespan_after_min": float(after["finish_min"].max()),
            "hoist_wait_before_min": float(before["queue_min"].sum()),
            "hoist_wait_after_min": float(after["queue_min"].sum()),
            "waste_before_kg": baseline_waste_kg,
            "waste_after_kg": waste_kg_after,
            "waste_saved_pct": waste_share_sum * 100.0,
            "waste_intensity_after_kg_per_kwp": waste_kg_after / total_kwp if total_kwp else 0.0,
            "waste_after_nok": waste_nok_after,
            "rework_before_pct": baseline_rework_pct,
            "rework_after_pct": rework_pct_after,
            "rework_hours_saved": rework_hours_saved,
            "first_time_right_after_pct": ftr_after,
            "motion_waste_before_share": motion_before["motion_waste_share"],
            "motion_waste_after_share": motion_after,
            "handling_dose_before_per_panel": motion_before["handling_dose_per_panel"],
            "handling_dose_after_per_panel": dose_after,
            "hand_travel_after_per_panel": hand_travel_after,
            "rater_kappa": rel["kappa"],
            "rater_icc": rel["duration_icc"],
            "rater_agreement_share": rel["code_agreement"],
            "sensor_travel_relative_mae_pct": sensor["relative_mae_pct"],
            "sensor_travel_corr": sensor["corr"],
            "intervention_cost_nok": intervention_cost,
            "installer_bonus_nok": worker_bonus,
            "bonus_per_installer_nok": worker_bonus / n_installers if n_installers else 0.0,
            "net_benefit_nok": net_benefit,
            "motion_codes": float(len(codebook())),
        }),
        data_source=input_label(data_inputs),
        data_inputs=data_inputs,
        assumptions=[
            "All site, waste, movement, cost and sensor inputs are seeded synthetic method data; no FUSen site records or video are used.",
            "Waste streams: packaging, rail offcut, cable offcut, module breakage, fastener/sealant and leftover stock, each with a cause code.",
            "Measure effect shares, costs and quality gains are scenario assumptions. A controlled pilot must estimate them.",
            "All savings and bonuses are hypothetical. No field verification or payout authorisation.",
            f"Sample replay only: {crews} two-person crews, one shared hoist, {panels_per_lift} panels per lift, {hoist_cycle_min:g} min per lift. Wait totals are crew-minutes.",
            "One coded cycle per panel. Selected measures reduce waste time only. Replay excludes weather and shift breaks and adds no monetary savings.",
            "Incentive effect on behaviour is not assumed; the pilot compares team gain-share with a quality gate against current practice.",
            "Movement taxonomy has 11 task-level codes. Motion waste share is a diagnostic, not a pay metric.",
            "Handling dose = sum(load kg x posture factor) per panel; posture factor is 1.0 neutral, 1.5 moderate, 2.5 awkward, 3.0 severe.",
            f"Double-coding reliability on the synthetic sample: kappa {rel['kappa']:.2f}, ICC {rel['duration_icc']:.2f}; targets are {0.80:.2f} and {0.90:.2f}.",
            f"Sensor travel validation is simulated (relative MAE {sensor['relative_mae_pct']:.1f} %); pose or IMU data must be checked against human codes before use.",
            "Measures are one portfolio campaign; multiply recurring savings over the expected life only after a pilot confirms they repeat.",
        ],
        pilot=("One FUSen site and 2 crews for 2 to 4 weeks: time study, waste weigh-in, 20 coded cycles per task, "
               "two coders on 20 % of video, 10 worker interviews and a debrief loop. Then test team gain-share "
               "with a quality gate in a multiple-baseline design across crews."),
        table=table,
    )
