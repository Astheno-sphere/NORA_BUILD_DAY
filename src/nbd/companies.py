"""Company database: load, rank, print, and enrich from the Brønnøysund register.

    from nbd.companies import load, profile
    profile("vegvesen")         # facts with sources, hypotheses, questions, linked solutions + data
    nbd companies               # sorted table
    nbd companies --enrich      # fill `registry` from data.brreg.no (Actions or laptop)
"""

from __future__ import annotations

import json
from datetime import date
from importlib import resources
from pathlib import Path

import yaml

from .connectors import live

DB = Path(str(resources.files("nbd") / "data" / "companies.yaml"))
REGISTRY = DB.with_name("companies_registry.json")   # machine-written, merged on load


def load(path: Path = DB) -> dict:
    db = yaml.safe_load(path.read_text())
    reg_path = path.with_name("companies_registry.json")
    if reg_path.exists():
        reg = json.loads(reg_path.read_text())
        for key, rec in reg.get("companies", {}).items():
            if key in db["companies"]:
                db["companies"][key]["registry"] = rec
                db["companies"][key].setdefault("orgnr", rec.get("orgnr"))
    return db


def ranked(db: dict | None = None) -> list[tuple[str, dict]]:
    db = db or load()
    return sorted(db["companies"].items(), key=lambda kv: kv[1].get("priority", 99))


def profile(key: str, db: dict | None = None) -> dict:
    db = db or load()
    c = db["companies"].get(key)
    if c is None:
        raise KeyError(f"unknown company {key}; choose from {', '.join(db['companies'])}")
    return {"key": key, **c}


def enrich(path: Path = DB) -> dict[str, str]:
    """Look each company up in Enhetsregisteret; write companies_registry.json. Returns status per key."""
    db = yaml.safe_load(path.read_text())
    out, status = {}, {}
    for key, c in db["companies"].items():
        rec, src = live.brreg_lookup(orgnr=c.get("orgnr"), name=c.get("search_name") or c["name"])
        status[key] = src if rec else "not found"
        if rec:
            out[key] = rec
    if any(v == "live" for v in status.values()):
        reg = path.with_name("companies_registry.json")
        reg.write_text(json.dumps({"source": "data.brreg.no Enhetsregisteret", "fetched": date.today().isoformat(),
                                   "companies": out}, indent=2, ensure_ascii=False))
    return status
