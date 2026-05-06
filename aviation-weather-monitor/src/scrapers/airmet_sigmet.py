"""
Fetches G-AIRMET and AIRSIGMET icing advisories from aviationweather.gov.
Checks whether any active icing advisory covers the airport's location
using a proper point-in-polygon test.
"""

import logging
import requests
from config.settings import Settings
from src.utils.cache import Cache

logger = logging.getLogger(__name__)

_BASE = "https://aviationweather.gov/api/data"


def _point_in_polygon(lat: float, lon: float, poly: list) -> bool:
    """Ray-casting algorithm: True if (lat, lon) is inside the polygon."""
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        lat_i, lon_i = poly[i]
        lat_j, lon_j = poly[j]
        if ((lat_i > lat) != (lat_j > lat)) and \
           (lon < (lon_j - lon_i) * (lat - lat_i) / (lat_j - lat_i) + lon_i):
            inside = not inside
        j = i
    return inside


class AirmetSigmetScraper:
    def __init__(self, settings: Settings):
        self.cache = Cache(settings.cache_dir, ttl_seconds=settings.cache_ttl_seconds)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "aviation-weather-monitor/1.0"

    def has_icing_advisory(self, airport: dict) -> bool:
        """Return True if any active icing AIRMET or SIGMET polygon contains the airport."""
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
        if not coords:
            return False
        try:
            if isinstance(coords[0], dict):
                poly = [(p["lat"], p["lon"]) for p in coords if "lat" in p and "lon" in p]
            else:
                poly = [(pair[0], pair[1]) for pair in coords if len(pair) >= 2]
            if len(poly) < 3:
                return False
            return _point_in_polygon(lat, lon, poly)
        except (IndexError, KeyError, TypeError, ZeroDivisionError):
            return False

    def _fetch(self, url: str, params: dict) -> list:
        try:
            resp = self.session.get(url, params=params, timeout=15)
            resp.raise_for_status()
            if not resp.text.strip():
                logger.debug("AIRMET/SIGMET returned empty body: %s %s", url, params)
                return []
            result = resp.json()
            return result if isinstance(result, list) else []
        except requests.RequestException:
            logger.exception("AIRMET/SIGMET fetch failed: %s %s", url, params)
            return []
