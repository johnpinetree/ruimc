"""
Fetches METAR and TAF data from the aviationweather.gov ADDS Text Server API.
Falls back to api.weather.gov observations if aviationweather.gov is unavailable.
"""

import logging
import requests
from config.settings import Settings
from src.utils.cache import Cache

logger = logging.getLogger(__name__)

_AVWX_BASE = "https://aviationweather.gov/api/data"
_NWS_BASE = "https://api.weather.gov"
_METERS_TO_FEET = 3.28084
_METERS_PER_SM = 1609.344


def _normalize_nws_obs(obs: dict) -> dict:
    """Convert api.weather.gov observation JSON to the METAR-like dict format used internally."""
    props = obs.get("properties", {})

    vis_m = (props.get("visibility") or {}).get("value")
    vis_sm = round(vis_m / _METERS_PER_SM, 1) if vis_m is not None else None

    sky = []
    for layer in props.get("cloudLayers") or []:
        cover = layer.get("amount", "")
        base_m = (layer.get("base") or {}).get("value")
        if cover and base_m is not None:
            sky.append({"cover": cover, "base": round(base_m * _METERS_TO_FEET)})

    temp = (props.get("temperature") or {}).get("value")

    return {
        "obsTime": props.get("timestamp"),
        "visib": str(vis_sm) if vis_sm is not None else None,
        "sky": sky,
        "temp": temp,
    }


class AVWXScraper:
    def __init__(self, settings: Settings):
        self.cache = Cache(settings.cache_dir, ttl_seconds=settings.cache_ttl_seconds)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "aviation-weather-monitor/1.0"

    def get_metar(self, icao: str) -> dict:
        cache_key = f"metar_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        result = self._fetch_avwx_metar(icao) or self._fetch_nws_metar(icao)
        self.cache.set(cache_key, result)
        return result

    def get_taf(self, icao: str) -> dict:
        cache_key = f"taf_{icao}"
        if cached := self.cache.get(cache_key):
            return cached

        data = self._fetch(f"{_AVWX_BASE}/taf", {"ids": icao, "format": "json"})
        result = data[0] if data else {}
        self.cache.set(cache_key, result)
        return result

    def _fetch_avwx_metar(self, icao: str) -> dict:
        data = self._fetch(
            f"{_AVWX_BASE}/metar",
            {"ids": icao, "format": "json", "hours": 2},
        )
        return data[0] if data else {}

    def _fetch_nws_metar(self, icao: str) -> dict:
        url = f"{_NWS_BASE}/stations/{icao}/observations/latest"
        try:
            resp = self.session.get(url, params={"require_qc": "false"}, timeout=15)
            resp.raise_for_status()
            result = _normalize_nws_obs(resp.json())
            if result.get("obsTime"):
                logger.info("METAR fallback to NWS succeeded for %s", icao)
                return result
        except requests.RequestException:
            logger.exception("NWS METAR fallback failed for %s", icao)
        return {}

    def _fetch(self, url: str, params: dict) -> list:
        try:
            resp = self.session.get(url, params=params, timeout=15)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception("AVWX fetch failed: %s %s", url, params)
            return []
