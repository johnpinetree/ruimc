"""
Rule-based IMC / marginal VFR detector.

Flight categories (FAA):
  VFR:   ceiling > 3000 ft  AND vis > 5 SM
  MVFR:  ceiling 1000–3000  OR  vis 3–5 SM
  IFR:   ceiling 500–999    OR  vis 1–2 SM
  LIFR:  ceiling < 500      OR  vis < 1 SM
"""

from datetime import datetime
from src.scrapers.parser import ceiling_from_metar, visibility_to_sm

# NWS confidence qualifiers indicating low enough probability to stay VFR
_SLIGHT_CHANCE = ["slight chance", "isolated", "patchy"]

# Weather keywords mapped to flight categories (checked in order)
_KEYWORD_CATEGORIES = [
    ("IFR",  ["dense fog", "heavy fog", "thick fog"]),
    ("MVFR", ["fog", "rain", "shower", "drizzle", "snow", "sleet",
              "mist", "thunderstorm", "freezing rain", "freezing drizzle"]),
]

# Specific phenomena to surface in the Slack output
_PRECIP_TERMS = [
    "freezing drizzle", "freezing rain", "drizzle", "rain",
    "snow", "sleet", "hail", "thunderstorm", "fog",
]

_CATEGORY_EMOJI = {
    "VFR":  ":large_green_circle:",
    "MVFR": ":large_yellow_circle:",
    "IFR":  ":red_circle:",
    "LIFR": ":large_purple_circle:",
}


class IMCDetector:
    # ------------------------------------------------------------------ #
    # METAR / TAF  (current & short-term)                                 #
    # ------------------------------------------------------------------ #

    def check(self, airport: dict, metar: dict, taf: dict) -> list[str]:
        alerts = []
        ceil_threshold = airport.get("ceiling_ft", 1000)
        vis_threshold = airport.get("visibility_sm", 3.0)
        alerts.extend(self._check_metar(metar, ceil_threshold, vis_threshold))
        alerts.extend(self._check_taf(taf, ceil_threshold, vis_threshold))
        return alerts

    def _check_metar(self, metar: dict, ceil_threshold: int, vis_threshold: float) -> list[str]:
        alerts = []
        ceiling = ceiling_from_metar(metar)
        vis = visibility_to_sm(metar.get("visib"))
        if ceiling is not None and ceiling <= ceil_threshold:
            alerts.append(f"Current ceiling {ceiling} ft ≤ threshold {ceil_threshold} ft")
        if vis is not None and vis <= vis_threshold:
            alerts.append(f"Current visibility {vis} SM ≤ threshold {vis_threshold} SM")
        return alerts

    def _check_taf(self, taf: dict, ceil_threshold: int, vis_threshold: float) -> list[str]:
        alerts = []
        for period in taf.get("fcsts") or []:
            time_from = period.get("timeFrom", "unknown")
            ceiling = ceiling_from_metar(period)
            vis = visibility_to_sm(period.get("visib"))
            if ceiling is not None and ceiling <= ceil_threshold:
                alerts.append(
                    f"TAF period {time_from}: ceiling {ceiling} ft ≤ threshold {ceil_threshold} ft"
                )
            if vis is not None and vis <= vis_threshold:
                alerts.append(
                    f"TAF period {time_from}: visibility {vis} SM ≤ threshold {vis_threshold} SM"
                )
        return alerts

    # ------------------------------------------------------------------ #
    # NWS 7-day outlook                                                   #
    # ------------------------------------------------------------------ #

    def classify_nws_periods(
        self,
        periods: list[dict],
        daily_min_vis: dict | None = None,
        max_days: int = 7,
    ) -> list[dict]:
        """
        Classify daytime NWS forecast periods into flight category summaries.

        Each returned dict contains:
          date_str, date_key, category, potential, short_forecast,
          high_temp_f, min_vis_sm, precip_keywords
        """
        daily_min_vis = daily_min_vis or {}
        result = []

        for period in periods:
            if not period.get("isDaytime", True):
                continue
            if len(result) >= max_days:
                break

            start_time = period.get("startTime", "")
            date_key = start_time[:10]
            short = period.get("shortForecast", "")
            min_vis_sm = daily_min_vis.get(date_key)

            category, potential = _classify_period(short.lower(), min_vis_sm)

            result.append({
                "date_str": _format_period_date(start_time),
                "date_key": date_key,
                "category": category,
                "potential": potential,
                "short_forecast": short,
                "high_temp_f": (
                    period.get("temperature")
                    if period.get("temperatureUnit") == "F"
                    else None
                ),
                "min_vis_sm": min_vis_sm,
                "precip_keywords": _extract_precip(short.lower()),
            })

        return result


# ------------------------------------------------------------------ #
# Module-level helpers                                                #
# ------------------------------------------------------------------ #

def _format_period_date(start_time: str) -> str:
    """'2026-04-07T06:00:00-06:00' → 'Tue Apr 07'"""
    try:
        return datetime.fromisoformat(start_time).strftime("%a %b %d")
    except (ValueError, TypeError):
        return start_time[:10]


def _classify_period(short_lower: str, min_vis_sm: float | None) -> tuple[str, bool]:
    """
    Returns (category, is_potential).
    is_potential=True means classification came from weather keywords rather
    than measured visibility — rendered as 'MVFR*' in the output.
    """
    # Quantitative visibility takes precedence when available
    if min_vis_sm is not None:
        if min_vis_sm < 1.0:
            return "LIFR", False
        if min_vis_sm < 3.0:
            return "IFR", False
        if min_vis_sm <= 5.0:
            return "MVFR", False
        # vis is VFR range — still run keyword check below

    # "Slight Chance / Isolated / Patchy" → not enough confidence to flag
    if any(q in short_lower for q in _SLIGHT_CHANCE):
        return "VFR", False

    for category, keywords in _KEYWORD_CATEGORIES:
        if any(k in short_lower for k in keywords):
            return category, True  # keyword-based = potential (*)

    return "VFR", False


def _extract_precip(short_lower: str) -> list[str]:
    return [term for term in _PRECIP_TERMS if term in short_lower]
