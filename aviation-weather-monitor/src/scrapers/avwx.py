"""
Fetches METAR and TAF data from the aviationweather.gov ADDS Text Server API.
No API key required.
"""

import logging
import requests
from config.settings import Settings
from src.utils.cache import Cache

logger = logging.getLogger(__name__)

_BASE = "https://aviationweather.gov/api/data"


class AVWXScraper:
    def __init__(self, settings: Settings):
        self.cache = Cache(settings.cache_dir, ttl_seconds=settings.cache_ttl_seconds)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "aviation-weather-monitor/1.0"

    def get_metar(self, icao: str) -> dict:
        cache_key = f"metar_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        url = f"{_BASE}/metar"
        params = {"ids": icao, "format": "json", "hours": 2}
        data = self._fetch(url, params)
        result = data[0] if data else {}
        self.cache.set(cache_key, result)
        return result

    def get_taf(self, icao: str) -> dict:
        cache_key = f"taf_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        url = f"{_BASE}/taf"
        params = {"ids": icao, "format": "json"}
        data = self._fetch(url, params)
        result = data[0] if data else {}
        self.cache.set(cache_key, result)
        return result

    def _fetch(self, url: str, params: dict) -> list:
        try:
            resp = self.session.get(url, params=params, timeout=15)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception("AVWX fetch failed: %s %s", url, params)
            return []
