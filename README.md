# NORA Build Day

Toolkit for **Problem-Solving Day: AI Students Meet Companies** (NORA + Digital Norway,
16 Dec 2026, Domus Bibliotheca, Oslo). Companies: Grieg, Siemens, FUSen, Statsbygg,
Glitre Nett, Statens vegvesen.

One working demo per company, each built in three layers: **baseline, then ML, then
optimisation**. Real Norwegian data sources are wired in, an MCP server lets Claude drive
everything, and the whole thing runs offline.

## Quick start

```bash
git clone https://github.com/Astheno-sphere/NORA_BUILD_DAY && cd NORA_BUILD_DAY
make setup && source .venv/bin/activate
cp .env.example .env        # optional: add FROST_CLIENT_ID
nbd prefetch                # at home, on good Wi-Fi: verifies APIs, fills .cache/
nbd demo all                # six demos -> out/*.json + out/*.csv
NBD_OFFLINE=1 nbd demo all  # what you run at the venue if Wi-Fi fails
pytest
```

## Use it from Claude (MCP)

Claude Desktop `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "nora-build-day": {
      "command": "/ABSOLUTE/PATH/NORA_BUILD_DAY/.venv/bin/nbd-mcp",
      "env": { "NBD_OFFLINE": "0", "NBD_CACHE_DIR": "/ABSOLUTE/PATH/NORA_BUILD_DAY/.cache" }
    }
  }
}
```

Claude Code: `claude mcp add nora-build-day -- /ABSOLUTE/PATH/NORA_BUILD_DAY/.venv/bin/nbd-mcp`

Tools: `list_sources`, `get_spot_prices`, `get_temperature`, `get_pv_production`,
`get_road_objects`, `get_traffic_points`, `optimise_battery`, `optimise_portfolio`,
`optimise_speeds`, `solve_fusen`, `solve_glitre`, `solve_vegvesen`, `solve_statsbygg`,
`solve_siemens`, `solve_grieg`.

## Demo results (offline, synthetic data, seeded)

| Company | Headline |
|---|---|
| FUSen | 400 kWh battery: peak 197 -> 115 kW, about 121k NOK/yr est. |
| Glitre Nett | Forecast MAPE 10.8 % -> 7.7 %; overload hours 43 -> 5 with 600 kWh flex |
| Statens vegvesen | Same 60 MNOK: 3.1 -> 5.4 avoided accidents (5 y) vs black-spot list |
| Statsbygg | Same 120 MNOK: 3.4 -> 7.1 GWh/yr saved vs worst-first |
| Siemens | Alarm lead time 43 h -> 169 h, no false alarm events |
| Grieg | 7 % less fuel on the voyage with 6 h total slack |

These numbers come from synthetic data and show the method. Never present them as company
results; every output carries `data_source`.

## Layout

See [ARCHITECTURE.md](ARCHITECTURE.md). Resume state for multi-session work:
[STATE.md](STATE.md). Table playbook: [docs/PLAYBOOK.md](docs/PLAYBOOK.md).
