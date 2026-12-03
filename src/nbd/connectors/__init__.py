"""Data connectors. Import `live` for real APIs (with fallback) and `synthetic` for generators."""

from . import live, synthetic

REGISTRY = {
    "spot_prices": {"fn": live.spot_prices, "source": "hvakosterstrommen.no (Nord Pool day-ahead)", "key": None},
    "temperature": {"fn": live.temperature, "source": "met.no Frost API", "key": "FROST_CLIENT_ID"},
    "pv_production": {"fn": live.pv_production, "source": "EU JRC PVGIS", "key": None},
    "nvdb_objects": {"fn": live.nvdb_objects, "source": "Statens vegvesen NVDB API Les v4", "key": None},
    "traffic_points": {"fn": live.traffic_points, "source": "Statens vegvesen Trafikkdata GraphQL", "key": None},
    "traffic_hourly": {"fn": live.traffic_hourly, "source": "Statens vegvesen Trafikkdata GraphQL", "key": None},
}

__all__ = ["live", "synthetic", "REGISTRY"]
