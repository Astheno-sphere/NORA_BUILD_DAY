"""Research sidecar. No result here can override a workflow refusal."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from importlib import import_module, metadata
import json
from pathlib import Path
import platform
from time import perf_counter
from uuid import uuid4

from . import canonical_json, parse_json, sha256_json
from .workflow import source_digest

WORKSPACES = {"winter": "vegvesen_winter", "safety": "vegvesen",
              "solar": "fusen", "install": "fusen_install"}


def simple(value):
    if hasattr(value, "tolist"):
        return value.tolist()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def plain(data):
    return json.loads(json.dumps(data, default=simple, allow_nan=False))


def manifest(model, inputs, output, elapsed, parent=None):
    from ..system import DEMO_META, load_contract
    demo = WORKSPACES.get(model, model)
    contract = load_contract(DEMO_META[demo]["contract"]) if demo in DEMO_META else None
    audit = output.get("audit", {})
    versions = {"python": platform.python_version()}
    for dist in ("numpy", "pandas", "scipy", "scikit-learn", "ortools"):
        try:
            versions[dist] = metadata.version(dist)
        except metadata.PackageNotFoundError:
            continue
    fields = ("seed", "solver_status", "gap", "violations", "baseline", "uncertainty", "evidence")
    audit = {field: audit.get(field) for field in fields}
    if audit["seed"] is None:
        audit["seed"] = inputs.get("seed")
    return dict(schema="nbd.research/1", id=uuid4().hex, parent=parent,
                created=datetime.now(timezone.utc).isoformat(), model=model,
                version=source_digest(), environment=versions, contract=contract,
                parameters=inputs, input_digest=sha256_json(inputs),
                output_digest=sha256_json(output), elapsed_s=elapsed, audit=audit,
                missing=[k for k in fields if audit[k] is None],
                classification="Unvalidated simulation · synthetic or user-supplied assumptions",
                field_verified=False, operational_release=False)


def execute(model, inputs, parent=None):
    if model not in WORKSPACES or not isinstance(inputs, dict):
        raise ValueError("Select a workspace and supply named inputs")
    if parent is not None and (not isinstance(parent, str) or len(parent) > 80):
        raise ValueError("Invalid experiment reference")
    # Preserve a separate exact snapshot before a model can consume or modify inputs.
    snapshot = parse_json(canonical_json(inputs))
    module = import_module(f"nbd.engines.{model}_lab")
    start = perf_counter()
    output = plain(module.run(inputs))
    elapsed = perf_counter() - start
    record = manifest(model, snapshot, output, elapsed, parent)
    from .research_checks import screens
    record["arithmetic_checks"] = screens(model, output)
    failed = [k for k, ok in record["arithmetic_checks"].items() if not ok]
    if failed:
        raise ValueError("Independent arithmetic screens failed: " + ", ".join(failed))
    return dict(record=record, result=output)


def verify(packet, replay=False):
    record = packet["record"]
    checks = {"input": sha256_json(record["parameters"]) == record["input_digest"],
              "output": sha256_json(packet["result"]) == record["output_digest"],
              "source": source_digest() == record["version"]}
    if replay and all(checks.values()):
        other = execute(record["model"], record["parameters"])
        checks["replay"] = other["record"]["output_digest"] == record["output_digest"]
    return checks


def main():
    parser = argparse.ArgumentParser(description="Inspect a private research export offline")
    parser.add_argument("packet", type=Path)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    packet = parse_json(args.packet.read_bytes())
    checks = verify(packet, args.replay)
    print(canonical_json(checks))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
