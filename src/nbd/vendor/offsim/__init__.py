"""Modules borrowed from Astheno-sphere/offshore_simulations (MIT, same author), pinned at 0ef8c0d.

    operability   PSV wave-height bands: speed loss, service factor, wait-on-weather (Gribkovskaia 2022)
    barentswatch  BarentsWatch AIS API client (OAuth2; BW_CLIENT_ID / BW_CLIENT_SECRET)
    entur         Entur realtime vehicles + departures (ENTUR_CLIENT_NAME)
    ais           AIS normalise / filter / tracks / port calls / calibration (movingpandas, pyais optional)
    contract      haversine_m and MOVING, the two names ais.py needs

Only edit: `from offsim.contract` -> `from .contract` in ais.py. To update, re-copy from upstream
(tools/sync_offsim.sh) and re-run the tests.
"""

UPSTREAM = "https://github.com/Astheno-sphere/offshore_simulations"
PINNED = "0ef8c0d"
