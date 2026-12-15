"""One result shape for every solution, so CLI, MCP and slides read the same thing."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass
class Result:
    company: str
    problem: str
    approach: list[str]                 # the three layers: baseline -> ML -> optimise
    kpis: dict[str, float]              # headline numbers, before vs after
    data_source: str                    # "live", "cache" or "synthetic"
    assumptions: list[str] = field(default_factory=list)
    pilot: str = ""                     # the 2 to 4 week pilot you propose at the table
    table: pd.DataFrame | None = None   # detailed output, written to CSV
    data_inputs: list[dict[str, Any]] = field(default_factory=list)  # one labelled entry per input

    def summary(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("table")
        d["kpis"] = {k: round(float(v), 3) for k, v in self.kpis.items()}
        return d

    def to_text(self) -> str:
        lines = [f"[{self.company}] {self.problem}", f"  data: {self.data_source}"]
        if self.data_inputs:
            lines.append("  inputs: " + ", ".join(f"{i['key']}:{i['level']}" for i in self.data_inputs))
        lines += [f"  {i + 1}. {a}" for i, a in enumerate(self.approach)]
        lines += [f"  {k}: {v:,.2f}" for k, v in self.kpis.items()]
        if self.pilot:
            lines.append(f"  pilot: {self.pilot}")
        return "\n".join(lines)

    def save(self, out_dir: Path) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = self.company.lower().replace(" ", "_")
        (out_dir / f"{slug}.json").write_text(json.dumps(self.summary(), indent=2, ensure_ascii=False))
        if self.table is not None:
            self.table.to_csv(out_dir / f"{slug}.csv", index=False)
        return out_dir / f"{slug}.json"
