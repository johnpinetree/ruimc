import logging
import re
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from src.core.llm_client import LLMClient
from src.scrapers.parser import ceiling_from_metar, visibility_to_sm

logger = logging.getLogger(__name__)


def _flight_category(ceiling_ft, vis_sm) -> str:
    cats = []
    if ceiling_ft is not None:
        cats.append("LIFR" if ceiling_ft < 500 else "IFR" if ceiling_ft < 1000 else "MVFR" if ceiling_ft <= 3000 else "VFR")
    if vis_sm is not None:
        cats.append("LIFR" if vis_sm < 1.0 else "IFR" if vis_sm < 3.0 else "MVFR" if vis_sm <= 5.0 else "VFR")
    for cat in ("LIFR", "IFR", "MVFR", "VFR"):
        if cat in cats:
            return cat
    return "VFR"


def _parse_dt(ts) -> datetime | None:
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
    s = str(ts).strip().replace(" ", "T").rstrip("Z")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _fmt_local(dt: datetime, tz) -> str:
    local = dt.astimezone(tz)
    return local.strftime("%H:%M")


_PROMPT = """Aviation weather forecast for a VFR pilot, under 25 words.
Current conditions are already stated. Only describe MVFR, IFR, or LIFR conditions — ignore VFR periods.
If current is non-VFR, say when it clears. If current is VFR, only mention upcoming non-VFR risks.
Times are local. Output ONLY the phrase — no preamble, no follow-up.
Examples of non-VFR current: "clears by 15:00, possible IMC again Friday", "clears by noon"
Examples of VFR current: "IFR expected 14:00–18:00", "Possible IMC Thursday morning"

Facts:
{facts}

Phrase:"""

_CATEGORY_WORDS = ("LIFR", "IFR", "MVFR", "VFR")


class LLMAnalyzer:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def summarize(
        self,
        airport: dict,
        metar: dict,
        taf: dict,
        classified_periods: list[dict],
        alerts: list[str],
        *,
        icing_advisory: bool = False,
    ) -> str:
        if self._all_vfr(metar, classified_periods, alerts, icing_advisory):
            return "VFR conditions for the next 7 days"

        ceiling = ceiling_from_metar(metar) if metar else None
        vis = visibility_to_sm(metar.get("visib")) if metar else None
        current_category = _flight_category(ceiling, vis)

        facts = self._build_facts(airport, metar, taf, classified_periods, icing_advisory)
        result = self.llm.generate(_PROMPT.format(facts=facts), max_tokens=200)
        if not result:
            logger.warning("LLM returned empty response for %s", airport["icao"])
            return f"{current_category} now" if current_category != "VFR" else ""

        match = re.search(r'"([^"]+)"', result)
        phrase = match.group(1).strip() if match else result.strip()

        if current_category != "VFR":
            for cat in _CATEGORY_WORDS:
                if phrase.upper().startswith(cat):
                    phrase = phrase[len(cat):].lstrip(" ,;-").lstrip("now").lstrip(" ,;-")
                    break
            phrase = f"{current_category} now, {phrase}" if phrase else f"{current_category} now"

        return phrase

    def _all_vfr(self, metar, classified_periods, alerts, icing_advisory) -> bool:
        if alerts or icing_advisory:
            return False
        ceiling = ceiling_from_metar(metar) if metar else None
        vis = visibility_to_sm(metar.get("visib")) if metar else None
        if _flight_category(ceiling, vis) != "VFR":
            return False
        return all(p["category"] == "VFR" for p in classified_periods)

    def _build_facts(self, airport, metar, taf, classified_periods, icing_advisory) -> str:
        try:
            tz = ZoneInfo(airport.get("timezone") or "UTC")
        except ZoneInfoNotFoundError:
            tz = ZoneInfo("UTC")

        lines = []

        ceiling = ceiling_from_metar(metar) if metar else None
        vis = visibility_to_sm(metar.get("visib")) if metar else None
        lines.append(f"Current: {_flight_category(ceiling, vis)}")

        # TAF periods (next 24h)
        # If current is non-VFR: show non-VFR periods plus the first VFR period (when it clears).
        # If current is VFR: show only non-VFR periods.
        current_non_vfr = lines[0].split(": ", 1)[1] != "VFR"
        now = datetime.now(tz=timezone.utc)
        cutoff = now + timedelta(hours=24)
        found_nonvfr_taf = False
        for period in (taf.get("fcsts") or [] if taf else []):
            tf = _parse_dt(period.get("timeFrom"))
            tt = _parse_dt(period.get("timeTo"))
            if not tf or not tt or tt <= now or tf >= cutoff:
                continue
            p_ceil = ceiling_from_metar(period)
            p_vis = visibility_to_sm(period.get("visib"))
            cat = _flight_category(p_ceil, p_vis)
            if cat != "VFR":
                lines.append(f"TAF: {cat} {_fmt_local(tf, tz)}–{_fmt_local(tt, tz)}")
                found_nonvfr_taf = True
            elif current_non_vfr and found_nonvfr_taf:
                lines.append(f"TAF: clears to VFR by {_fmt_local(tf, tz)}")
                break

        # First non-VFR long-term day
        for p in classified_periods:
            if p["category"] != "VFR":
                prefix = "Possible " if p.get("potential") else ""
                lines.append(f"Outlook: {prefix}{p['category']} {p['date_str']}")
                break

        if icing_advisory:
            lines.append("Icing advisory (AIRMET/SIGMET) in effect")

        return "\n".join(lines) if lines else "VFR, no significant hazards"
