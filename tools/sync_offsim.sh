#!/usr/bin/env bash
# Re-copy the vendored offsim modules from a local clone of offshore_simulations.
# Usage: tools/sync_offsim.sh /path/to/offshore_simulations
set -euo pipefail
SRC="${1:?path to offshore_simulations clone}"
SHA=$(git -C "$SRC" rev-parse --short HEAD)
V=src/nbd/vendor/offsim
for f in weather/operability.py traffic/barentswatch.py transit/entur.py traffic/ais.py; do
  n=$(basename "$f")
  { echo "# Vendored from Astheno-sphere/offshore_simulations@$SHA offsim/$f (MIT, same author). Do not edit here: change upstream, then re-copy."; cat "$SRC/offsim/$f"; } > "$V/$n"
done
sed -i 's/from offsim\.contract import/from .contract import/' "$V/ais.py"
sed -i "s/^PINNED = .*/PINNED = \"$SHA\"/" "$V/__init__.py"
echo "synced offsim@$SHA; now run: pytest"
