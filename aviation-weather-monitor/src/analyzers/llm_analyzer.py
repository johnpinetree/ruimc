"""
Uses the local Llama 3.2 model to produce a plain-English pilot briefing
from raw weather data. The rule-based detector runs first; this layer
adds narrative context and trend analysis.
"""

import json
import logging
from src.core.llm_client import LLMClient

logger = logging.getLogger(__name__)

_PROMPT_TEMPLATE = """You are a concise aviation weather briefer for a VFR pilot.
Describe how conditions at {icao} ({name}) will evolve from now through the next 7 days in 2-3 sentences.
Start from current conditions and walk through significant trends, VFR windows, and IMC threats with timing where possible.
Be specific and direct. Do not start with "Currently" and do not repeat the airport name.

METAR: {metar}
TAF (next 24h): {taf}
Extended forecast: {nws}
Active advisories: {alerts}

Briefing:"""


class LLMAnalyzer:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def summarize(
        self,
        airport: dict,
        metar: dict,
        taf: dict,
        forecast: list[dict],
        alerts: list[str],
        *,
        icing_advisory: bool = False,
    ) -> str:
        all_alerts = list(alerts)
        if icing_advisory:
            all_alerts.append("Icing advisory (AIRMET/SIGMET) in effect")

        prompt = _PROMPT_TEMPLATE.format(
            icao=airport["icao"],
            name=airport.get("name", airport["icao"]),
            metar=self._compact(metar),
            taf=self._compact(taf),
            nws=self._compact(forecast),
            alerts="; ".join(all_alerts) if all_alerts else "none",
        )
        result = self.llm.generate(prompt, max_tokens=200)
        if not result:
            logger.warning("LLM returned empty response for %s", airport["icao"])
            return ""
        return result

    @staticmethod
    def _compact(obj) -> str:
        return json.dumps(obj, default=str)[:600]
