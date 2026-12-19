"""L4 validate, L5 present. report.json is the only number source; the brief reads nothing else.

G0 card / G1 baseline / G2 feasibility / G3 closed_loop / G4 provenance / G5 offline / G6 straddle.
Refusal: build() raises rather than returning a partial report. CLI, MCP answer and brief all
go through build(), so a failed run has no numbers to show at a table.

Provenance: relayed by Arshad 2026-12-04 (Qwen packet). Absorbed by Nordlys on
branch absorb/qwen-v1. Note: brief_html reads card.their_words as an attribute;
pass a DecisionCard, not a dict. Not executed on the VM; GitHub CI is the executor.
"""
from __future__ import annotations
import json, time, html
import math
from copy import deepcopy
from numbers import Real
from pathlib import Path

from .provenance import LEVELS, provenance_issues

GATES = ("G0_card", "G1_baseline", "G2_feasibility", "G3_closed_loop",
         "G4_provenance", "G5_offline", "G6_straddle")


class Refused(Exception):
    pass


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _entry_valid(entry, run_id):
    if not isinstance(entry, dict):
        return False
    value = entry.get("value")
    try:
        return (isinstance(value, Real) and not isinstance(value, bool)
                and math.isfinite(value) and _text(entry.get("unit"))
                and _text(entry.get("source")) and entry.get("run_id") == run_id)
    except (TypeError, ValueError, OverflowError):
        return False


def _validate_report(rep):
    """Reject malformed or unpassed reports at the presentation boundary.

    This is a structural safeguard, not an independent scientific attestation.
    """
    if not isinstance(rep, dict):
        raise Refused("Report must be an object.")
    gates, entries = rep.get("gates"), rep.get("entries")
    if not isinstance(gates, dict) or not isinstance(entries, dict):
        raise Refused("Report lacks structured gates or entries.")
    missing = [g for g in GATES if g not in gates]
    failed = [g for g, v in gates.items()
              if g not in GATES or not isinstance(v, dict) or v.get("passed") is not True]
    invalid = [k for k, v in entries.items()
               if not _text(k) or not _entry_valid(v, rep.get("run_id"))]
    inputs = rep.get("data_inputs", [])
    level = rep.get("data_source")
    provenance = []
    if not isinstance(inputs, list) or level not in (*LEVELS, "mixed"):
        provenance.append("invalid input list or provenance level")
    elif inputs:
        provenance.extend(provenance_issues(level, inputs))
    elif level in ("live", "cache", "mixed"):
        provenance.append("real or mixed report needs per-input provenance")
    if not all(_text(rep.get(k)) for k in ("run_id", "company", "created")):
        provenance.append("missing run metadata")
    if missing or failed or invalid or not entries or provenance:
        raise Refused(json.dumps({"missing_gates": missing, "failed_gates": failed,
                                  "invalid_numbers": invalid, "provenance_issues": provenance,
                                  "empty_report": not entries}, indent=1, default=str))


class Report:
    def __init__(self, run_id, company, data_source="synthetic", data_inputs=None):
        self.run_id, self.company, self.data_source = run_id, company, data_source
        self.data_inputs = list(data_inputs or [])
        self.entries, self.gates = {}, {}
        self.created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def add(self, kpi, value, unit, source):
        if not _text(source):
            raise Refused(f"{kpi}: no source. Numbers without provenance do not enter a report.")
        entry = {"value": value, "unit": unit, "source": source, "run_id": self.run_id}
        if not _text(kpi) or not _entry_valid(entry, self.run_id):
            raise Refused(f"{kpi}: KPI requires a finite numeric value, name and unit.")
        entry["value"] = float(value)
        self.entries[kpi] = entry
        return self

    def gate(self, name, passed, detail=""):
        if name not in GATES:
            raise KeyError(name)
        if type(passed) is not bool:
            raise Refused(f"{name}: gate verdict must be an explicit boolean.")
        self.gates[name] = {"passed": passed, "detail": str(detail)}
        return self

    def build(self):
        rep = {"run_id": self.run_id, "company": self.company, "created": self.created,
               "data_source": self.data_source, "data_inputs": self.data_inputs,
               "gates": self.gates, "entries": self.entries}
        _validate_report(rep)
        return deepcopy(rep)

    def write(self, path):
        rep = self.build()
        Path(path).write_text(json.dumps(rep, indent=2, ensure_ascii=False, allow_nan=False))
        return rep


def brief_html(rep, card=None, palette=("#6B1E2E", "#C9A227", "#24242A", "#F6F1E7")):
    """One self-contained HTML file. No server, no build step, no network, prints to A4.
    Reads rep['entries'] only: it cannot render a number that is not in the report."""
    _validate_report(rep)
    ox, gold, ch, paper = palette
    rows = "".join(f"<tr><td>{html.escape(k)}</td><td class=n>{v['value']:,.4g}</td>"
                   f"<td>{html.escape(v['unit'])}</td><td class=s>{html.escape(v['source'])}</td></tr>"
                   for k, v in rep["entries"].items())
    gates = "".join(f"<span class=g>{g}</span>" for g, v in rep["gates"].items() if v["passed"])
    warn = "" if rep["data_source"] == "live" else \
        f"<p class=w>Data: {html.escape(rep['data_source'])}. Method, not company results.</p>"
    inputs = ""
    if rep.get("data_inputs"):
        input_rows = []
        for item in rep["data_inputs"]:
            detail = str(item.get("source") or "")
            extras = []
            if item.get("rows"):
                extras.append(f"{int(item['rows']):,} rows")
            if item.get("note"):
                extras.append(str(item["note"]))
            if extras:
                detail = (detail + " - " if detail else "") + "; ".join(extras)
            input_rows.append(
                f"<tr><td><span class=lv>{html.escape(str(item.get('level', 'labelled')))}</span> "
                f"{html.escape(str(item.get('label') or item.get('key', '')))}</td>"
                f"<td class=s>{html.escape(detail)}</td></tr>")
        inputs = "<h2>Data inputs</h2><table>" + "".join(input_rows) + "</table>"
    said = f"<p class=q>&ldquo;{html.escape(card.their_words)}&rdquo;</p>" if card and card.their_words else ""
    return f"""<!doctype html><meta charset=utf-8><title>{html.escape(rep['company'])}</title>
<style>
@page{{size:A4;margin:14mm}}
body{{font:14px/1.45 Montserrat,Helvetica,Arial,sans-serif;color:{ch};background:{paper};
max-width:820px;margin:24px auto;padding:0 18px}}
h1{{font-size:22px;margin:0 0 2px;color:{ox}}}
h2{{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:{ox};margin:20px 0 6px}}
table{{width:100%;border-collapse:collapse}} td{{padding:5px 6px;border-bottom:1px solid #0001}}
.n{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}}
.s{{font-size:11px;opacity:.65}}
.g{{display:inline-block;font-size:10px;border:1px solid {gold};border-radius:3px;
padding:1px 5px;margin:0 3px 3px 0}}
.w{{background:{gold}22;border-left:3px solid {gold};padding:6px 9px;font-size:12px}}
.lv{{display:inline-block;min-width:52px;padding:1px 5px;border:1px solid #0003;border-radius:3px;
font-size:9px;letter-spacing:.08em;text-transform:uppercase;text-align:center}}
.q{{border-left:3px solid {ox};padding:4px 10px;font-style:italic}}
footer{{margin-top:22px;font-size:10px;opacity:.6}}
</style>
<h1>{html.escape(rep['company'])}</h1>{said}{warn}
{inputs}
<h2>Numbers</h2><table>{rows}</table>
<h2>Gates passed</h2>{gates}
<footer>run {html.escape(rep['run_id'])} &middot; {html.escape(rep['created'])} &middot;
every number above traces to this run</footer>"""
