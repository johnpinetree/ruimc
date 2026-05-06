"""
Quick smoke test: sends a hello-world message to your Slack channel.
Run from the project root:

    python scripts/test_slack.py
"""

import sys
from pathlib import Path

# Allow imports from the project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import Settings
from src.core.notifier import Notifier


def main():
    settings = Settings()

    if not settings.slack_webhook_url or settings.slack_webhook_url.startswith(
        "https://hooks.slack.com/services/YOUR"
    ):
        print("ERROR: SLACK_WEBHOOK_URL is not configured in config/secrets.env")
        sys.exit(1)

    print(f"Sending test message to {settings.slack_channel} ...")
    notifier = Notifier(settings)
    notifier.send_message(
        ":white_check_mark: *aviation-weather-monitor* is connected. "
        "Hello from your mini PC!"
    )
    print("Done. Check your Slack channel.")


if __name__ == "__main__":
    main()
