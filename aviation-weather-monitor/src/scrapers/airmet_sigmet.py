"""
Fetches G-AIRMET and AIRSIGMET icing advisories from aviationweather.gov.
Checks whether any active icing advisory covers the airport's location.
"""

import logging
import requests
from config.settings import Settings
from src.utils.cache import Cache

logger = logging.getLogger(__name__)

_BASE = "https://aviationweather.gov/api/data"

# Bounding box padding in degrees (~60–120 nm at mid-latitudes)
_BBOX_PAD = 1.0


class AirmetSigmetScraper:
    def __init__(self, settings: Settings):
        self.cache = Cache(settings.cache_dir, ttl_seconds=settings.cache_ttl_seconds)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "aviation-weather-monitor/1.0"

    def has_icing_advisory(self, airport: dict) -> bool:
        """Return True if any active icing AIRMET or SIGMET covers the airport."""
        lat = airport.get("lat")
        lon = airport.get("lon")
        if lat is None or lon is None:
            return False

        for item in self._get_icing_airmets() + self._get_icing_sigmets():
            coords = item.get("coords") or []
            if self._coords_cover(coords, lat, lon):
                return True
        return False

    def _get_icing_airmets(self) -> list:
        cache_key = "gairmet_ice"
        if cached := self.cache.get(cache_key):
            return cached
        data = self._fetch(f"{_BASE}/gairmet", {"format": "json", "hazard": "ice"})
        self.cache.set(cache_key, data)
        return data

    def _get_icing_sigmets(self) -> list:
        cache_key = "airsigmet_ice"
        if cached := self.cache.get(cache_key):
            return cached
        data = self._fetch(f"{_BASE}/airsigmet", {"format": "json", "hazard": "ice"})
        self.cache.set(cache_key, data)
        return data

    def _coords_cover(self, coords: list, lat: float, lon: float) -> bool:
        """Bounding-box check: is (lat, lon) within the advisory polygon?"""
        if not coords:
            return False
        try:
            if isinstance(coords[0], dict):
                lats = [p["lat"] for p in coords if "lat" in p and "lon" in p]
                lons = [p["lon"] for p in coords if "lat" in p and "lon" in p]
            else:
                lats = [pair[0] for pair in coords if len(pair) >= 2]
                lons = [pair[1] for pair in coords if len(pair) >= 2]
            if not lats or not lons:
                return False
            pad = _BBOX_PAD
            return (
                min(lats) - pad <= lat <= max(lats) + pad
                and min(lons) - pad <= lon <= max(lons) + pad
            )
        except (IndexError, KeyError, TypeError):
            # Malformed coords — fail safe by assuming covered
            return True

    def _fetch(self, url: str, params: dict) -> list:
        try:
            resp = self.session.get(url, params=params, timeout=15)
            resp.raise_for_status()
            result = resp.json()
            return result if isinstance(result, list) else []
        except requests.RequestException:
            logger.exception("AIRMET/SIGMET fetch failed: %s %s", url, params)
            return []
