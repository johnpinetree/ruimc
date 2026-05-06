"""
Entry point for the aviation weather monitor.
Initializes config, starts the scheduler, and runs until interrupted.
"""

import logging
from config.settings import Settings
from src.core.scheduler import start_scheduler


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler("logs/app.log"),
            logging.StreamHandler(),
        ],
    )

    settings = Settings()
    start_scheduler(settings)


if __name__ == "__main__":
    main()
