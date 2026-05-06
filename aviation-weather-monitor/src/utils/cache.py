"""
Simple JSON disk cache with TTL. Avoids hammering the weather APIs on
every scheduler tick if the data hasn't expired yet.
"""

import json
import logging
import time
from pathlib import Path

logger = logging.getLogger(__name__)


class Cache:
    def __init__(self, cache_dir: Path, ttl_seconds: int = 1800):
        self.cache_dir = cache_dir
        self.ttl = ttl_seconds
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe_key = key.replace("/", "_").replace(" ", "_")
        return self.cache_dir / f"{safe_key}.json"

    def get(self, key: str):
        path = self._path(key)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text())
            if time.time() - payload["ts"] < self.ttl:
                return payload["data"]
        except (json.JSONDecodeError, KeyError, OSError):
            logger.debug("Cache miss / corrupt for %s", key)
        return None

    def set(self, key: str, data):
        path = self._path(key)
        try:
            path.write_text(json.dumps({"ts": time.time(), "data": data}, default=str))
        except OSError:
            logger.warning("Failed to write cache for %s", key)
