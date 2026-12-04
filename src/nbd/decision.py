"""L6 intake: Decision Card, five verbs, elicitation sheet, 48-hour follow-up.

Six companies, five verbs. When a pitch matches no pre-built demo you fill a card and pick a
verb; you do not need a tenth module. The card doubles as the capture sheet.
G0: every parameter has a source or assumption=True. Nothing here computes a KPI.

Provenance: relayed by Arshad 2026-12-04 (Qwen packet, unexecuted in its source
session). Absorbed by Nordlys on branch absorb/qwen-v1 with one fix:
from_sheet now supplies the required `cadence` field (default "ad hoc");
as pasted it raised TypeError. Not executed on the VM; GitHub CI is the executor.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
import json

VERBS = ("SELECT", "DISPATCH", "ROUTE", "SPEED", "DETECT")
WRAPPERS = ("CHOOSE",)


@dataclass
class Param:
    name: str
    unit: str
    value: float | str | None = None
    source: str = ""
    assumption: bool = False

    def ok(self):
        return bool(self.unit) and (bool(self.source) or self.assumption)


@dataclass
class DecisionCard:
    company: str
    decision: str
    owner: str
    cadence: str
    verb: str
    objective: str
    unit: str
    direction: str = "min"
    hard: list = field(default_factory=list)
    soft: list = field(default_factory=list)
    uncertainty: list = field(default_factory=list)
    baseline: str = ""
    params: list = field(default_factory=list)
    data_ask: list = field(default_factory=list)
    kpi: str = ""
    pilot: str = ""
    their_words: str = ""      # verbatim from the pitch. Never paraphrase this field.

    def violations(self):
        v = []
        if self.verb not in VERBS + WRAPPERS:
            v.append(f"verb {self.verb!r} not in {VERBS + WRAPPERS}")
        if not self.baseline:
            v.append("no baseline: their current policy must be stated and implementable")
        if self.direction not in ("min", "max"):
            v.append("direction must be min or max")
        if not self.unit:
            v.append("objective has no unit")
        v += [f"param {p.name!r} needs unit and source, or assumption=True"
              for p in self.params if not p.ok()]
        return v

    def to_json(self):
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


ELICIT = {
 "glitre": [("feeder_limit_kw", "kW", "Thermal limit of the feeder that hurts most?"),
            ("voll_nok_per_kwh", "NOK/kWh", "KILE rate for that customer group?"),
            ("queue_length", "connections", "How many connections are queued there?"),
            ("reinforce_mnok", "MNOK", "Cost and lead time to reinforce that feeder?"),
            ("flex_nok_per_kw_year", "NOK/kW/yr", "Do you buy local flex today, at what price?"),
            ("ams_months", "months", "Months of AMS you can release for one feeder?")],
 "fusen": [("peak_tariff_nok_per_kw", "NOK/kW/mo", "Which power tariff do customers pay?"),
           ("site_peak_kw", "kW", "Monthly peak at a typical site?"),
           ("kwp", "kWp", "Installed PV size?"),
           ("battery_capex_nok_per_kwh", "NOK/kWh", "Installed battery cost per kWh?"),
           ("export_price_factor", "-", "Export paid relative to spot?"),
           ("sites", "sites", "How many sites could a pilot cover?")],
 "vegvesen": [("budget_mnok", "MNOK", "This year's measure budget for one county?"),
              ("measure_catalogue", "-", "Where is the measure catalogue with unit costs?"),
              ("cmf_source", "-", "Which crash modification factors per measure type?"),
              ("contract_area", "-", "Which driftskontrakt area could we test on?"),
              ("shift_km", "km", "Plough shift limit?"),
              ("gps_logs", "-", "Do contract areas share plough GPS logs?")],
 "statsbygg": [("budget_mnok", "MNOK", "Retrofit budget?"),
               ("n_buildings", "buildings", "Buildings in scope?"),
               ("metered_share", "-", "Share with hourly metering?"),
               ("saving_source", "-", "Savings from energy model or past projects?"),
               ("grid_factor_gco2", "gCO2/kWh", "Which grid factor do you report against?"),
               ("doc_corpus", "-", "For RAG: which document set, who owns it?")],
 "siemens": [("unit", "-", "Digital Industries, Smart Infrastructure or Mobility?"),
             ("asset_class", "-", "Which asset class has most failures?"),
             ("labelled_failures", "failures", "Failures linked to work orders? How many labels?"),
             ("historian_years", "years", "Years of historian data?"),
             ("sample_rate", "Hz", "Tag sample rate?"),
             ("false_alarm_cost_nok", "NOK", "Cost of one unnecessary truck roll?")],
 "grieg": [("company", "-", "Which Grieg company is presenting?"),
           ("arrival_constraint", "-", "Arrival constraint per port or per voyage?"),
           ("noon_reports", "months", "Noon reports or engine logs, for how long?"),
           ("hs_service_limit", "m", "At what Hs does offloading stop?"),
           ("fuel_t_per_h_at", "t/h@kn", "Fuel burn at service speed?"),
           ("eua_price_eur", "EUR/t", "Which EUA price do you plan against?")],
}


def sheet(company):
    rows = ELICIT.get(company, [])
    lines = [f"# {company} capture sheet", "", "Their words (verbatim):", "_" * 60, ""]
    lines += [f"[ ] {n} [{u}] = ______   <- {q}" for n, u, q in rows]
    lines += ["", "Verb (circle): SELECT  DISPATCH  ROUTE  SPEED  DETECT  CHOOSE",
              "Name / email: " + "_" * 40]
    return "\n".join(lines)


def from_sheet(company, answers, verb, decision, owner, baseline, objective, unit,
               cadence="ad hoc", **kw):
    """answers: {name: (value, source)}. Use source='assumption' for anything you guessed."""
    units = {n: u for n, u, _ in ELICIT.get(company, [])}
    params = [Param(n, units.get(n, "?"), v, src, assumption=(src == "assumption"))
              for n, (v, src) in answers.items()]
    return DecisionCard(company=company, decision=decision, owner=owner, cadence=cadence,
                        verb=verb, objective=objective, unit=unit, baseline=baseline,
                        params=params, **kw)


def followup(card, report):
    """The 48-hour email. Every number comes from report entries, never from prose."""
    said = [p for p in card.params if p.source and not p.assumption]
    L = [f"Subject: {card.company} - {card.decision[:60]}", ""]
    if card.their_words:
        L += [f'You said: "{card.their_words}"', ""]
    L += [f"The decision: {card.decision} ({card.owner}, {card.cadence}).",
          f"Today: {card.baseline}", ""]
    if said:
        L += ["With the numbers you gave me:"]
        L += [f"  {p.name} = {p.value} {p.unit}  ({p.source})" for p in said] + [""]
    L += ["Result:"]
    L += [f"  {k}: {v['value']:,.4g} {v['unit']}  [{v['source']}]"
          for k, v in report["entries"].items()]
    assumed = [p.name for p in card.params if p.assumption]
    if assumed:
        L += ["", "Still assumed, ranking may move with your values: " + ", ".join(assumed)]
    if card.data_ask:
        L += ["", "To make this yours I need:"] + [f"  - {d}" for d in card.data_ask]
    if card.pilot:
        L += ["", f"Pilot: {card.pilot}"]
    L += ["", f"Reproduce: run {report['run_id']}. Every number above traces to it."]
    return "\n".join(L)
