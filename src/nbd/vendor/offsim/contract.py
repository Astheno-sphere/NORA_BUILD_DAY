# Vendored subset of Astheno-sphere/offshore_simulations@0ef8c0d offsim/contract.py (MIT, same author):
# only the two names ais.py needs.
import numpy as np

MOVING = {"sail", "fly", "drive", "walk"}
EARTH_R = 6_371_008.8


def haversine_m(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_R * np.arcsin(np.sqrt(a))
