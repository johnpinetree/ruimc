# Aviation Weather Monitor

Polls METAR/TAF from `aviationweather.gov` and extended forecasts from `api.weather.gov`,
detects potential IMC conditions, generates a plain-English briefing via a local Llama 3.2
model (Ollama), and sends alerts to Slack.

## Setup

```bash
# 1. Copy and fill in secrets
cp config/secrets.env config/secrets.env   # already exists — edit it

# 2. Edit your airports
vi config/airports.yaml

# 3. Run
chmod +x run.sh
./run.sh
```

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com/) running locally with `llama3.2:1b` pulled
- A Slack incoming webhook URL

## Configuration

| Variable | Default | Description |
|---|---|---|
| `SLACK_WEBHOOK_URL` | — | Slack incoming webhook |
| `SLACK_CHANNEL` | `#aviation-weather` | Target channel |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint |
| `OLLAMA_MODEL` | `llama3.2:1b` | Model name |
| `POLL_INTERVAL_MINUTES` | `30` | How often to check |

## Running as a service (systemd)

```ini
[Unit]
Description=Aviation Weather Monitor
After=network.target

[Service]
ExecStart=/home/pi/aviation-weather-monitor/run.sh
Restart=on-failure
WorkingDirectory=/home/pi/aviation-weather-monitor

[Install]
WantedBy=multi-user.target
```

## Tests

```bash
pytest
```
