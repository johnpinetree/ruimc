import logging
import requests
from config.settings import Settings

logger = logging.getLogger(__name__)


class LLMClient:
    """Thin wrapper around the Ollama local REST API."""

    def __init__(self, settings: Settings):
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model = settings.ollama_model
        self.timeout = settings.ollama_timeout_seconds

    def generate(self, prompt: str, max_tokens: int = 300) -> str:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"num_predict": max_tokens, "temperature": 0.3},
        }
        try:
            resp = requests.post(url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json().get("response", "").strip()
        except requests.RequestException:
            logger.exception("LLM request failed")
            return ""
