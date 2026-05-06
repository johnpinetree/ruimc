"""
Runs a single weather check cycle immediately — same logic as the scheduler,
no waiting for the poll interval. Useful for manual testing.

    python scripts/run_once.py
"""

import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler()],
)

from config.settings import Settings
from src.core.scheduler import run_weather_check

if __name__ == "__main__":
    settings = Settings()
    run_weather_check(settings)
