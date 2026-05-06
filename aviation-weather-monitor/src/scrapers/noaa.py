"""
Fetches extended forecasts and quantitative gridpoint data from api.weather.gov.
"""

import logging
import requests
from src.utils.cache import Cache
from config.settings import Settings

logger = logging.getLogger(__name__)

_BASE = "https://api.weather.gov"
_METERS_PER_SM = 1609.344


class NOAAScraper:
    def __init__(self, settings: Settings):
        self.cache = Cache(settings.cache_dir, ttl_seconds=settings.cache_ttl_seconds)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "aviation-weather-monitor/1.0",
                "Accept": "application/geo+json",
            }
        )

    def get_forecast(self, airport: dict) -> list[dict]:
        icao = airport["icao"]
        cache_key = f"noaa_forecast_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        grid = self._grid_info(airport)
        if not grid:
            return []

        periods = self._fetch_periods(grid["forecast_url"])
        self.cache.set(cache_key, periods)
        return periods

    def get_daily_min_visibility(self, airport: dict) -> dict[str, float]:
        """Returns {YYYY-MM-DD: min_vis_sm} keyed by UTC date from gridpoint data."""
        icao = airport["icao"]
        cache_key = f"noaa_vis_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        grid = self._grid_info(airport)
        if not grid:
            return {}

        result = self._fetch_daily_min_vis(grid["gridpoint_url"])
        self.cache.set(cache_key, result)
        return result

    def _grid_info(self, airport: dict) -> dict | None:
        """Resolves and caches NWS grid URLs for an airport."""
        icao = airport["icao"]
        cache_key = f"noaa_grid_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        lat = airport.get("lat")
        lon = airport.get("lon")
        if lat is None or lon is None:
            logger.warning("No lat/lon for %s — skipping NWS", icao)
            return None

        url = f"{_BASE}/points/{lat:.4f},{lon:.4f}"
        try:
            resp = self.session.get(url, timeout=15)
            resp.raise_for_status()
            props = resp.json()["properties"]
            info = {
                "forecast_url": props["forecast"],
                "gridpoint_url": (
                    f"{_BASE}/gridpoints/{props['gridId']}"
                    f"/{props['gridX']},{props['gridY']}"
                ),
            }
            self.cache.set(cache_key, info)
            return info
        except (requests.RequestException, KeyError):
            logger.exception("Failed to resolve NWS grid for %s", icao)
            return None

    def _fetch_periods(self, forecast_url: str) -> list[dict]:
        try:
            resp = self.session.get(forecast_url, timeout=15)
            resp.raise_for_status()
            return resp.json()["properties"]["periods"]
        except (requests.RequestException, KeyError):
            logger.exception("Failed to fetch NWS forecast from %s", forecast_url)
            return []

    def _fetch_daily_min_vis(self, gridpoint_url: str) -> dict[str, float]:
        try:
            resp = self.session.get(gridpoint_url, timeout=30)
            resp.raise_for_status()
            values = resp.json()["properties"]["visibility"]["values"]
        except (requests.RequestException, KeyError, TypeError):
            logger.exception("Failed to fetch gridpoint visibility from %s", gridpoint_url)
            return {}

        daily: dict[str, float] = {}
        for entry in values:
            valid_time = entry.get("validTime", "")
            value_m = entry.get("value")
            if value_m is None or value_m < 0 or not valid_time:
                continue
            date_key = valid_time[:10]  # YYYY-MM-DD (UTC)
            vis_sm = round(value_m / _METERS_PER_SM, 1)
            if date_key not in daily or vis_sm < daily[date_key]:
                daily[date_key] = vis_sm

        return daily
