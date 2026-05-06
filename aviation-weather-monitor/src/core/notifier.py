import logging
import requests
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from config.settings import Settings
from src.scrapers.parser import ceiling_from_metar, visibility_to_sm

logger = logging.getLogger(__name__)

_CATEGORY_EMOJI = {
    "VFR":  ":large_green_circle:",
    "MVFR": ":large_yellow_circle:",
    "IFR":  ":red_circle:",
    "LIFR": ":large_purple_circle:",
}
_SEPARATOR = "━" * 24

_COVER_NAMES = {
    "OVC": "Overcast", "BKN": "Broken", "SCT": "Scattered",
    "FEW": "Few", "SKC": "Sky Clear", "CLR": "Clear",
}

_CHANGE_LABELS = {"TEMPO": "Temporary", "BECMG": "Becoming"}


# ------------------------------------------------------------------ #
# Module-level helpers                                                #
# ------------------------------------------------------------------ #

def _flight_category(ceiling_ft: int | None, vis_sm: float | None) -> str:
    cats = []
    if ceiling_ft is not None:
        cats.append(
            "LIFR" if ceiling_ft < 500
            else "IFR" if ceiling_ft < 1000
            else "MVFR" if ceiling_ft <= 3000
            else "VFR"
        )
    if vis_sm is not None:
        cats.append(
            "LIFR" if vis_sm < 1.0
            else "IFR" if vis_sm < 3.0
            else "MVFR" if vis_sm <= 5.0
            else "VFR"
        )
    for cat in ("LIFR", "IFR", "MVFR", "VFR"):
        if cat in cats:
            return cat
    return "VFR"


def _format_clouds(sky: list) -> str:
    layers = [
        f"{_COVER_NAMES.get(l.get('cover', ''), l.get('cover', ''))} at {l['base']:,} ft AGL"
        for l in (sky or [])
        if isinstance(l, dict) and l.get("base") is not None
    ]
    return ", ".join(layers) if layers else "Sky Clear"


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


def _fmt_time(ts, tz=None) -> str:
    dt = _parse_dt(ts)
    if dt is None:
        return "?"
    if tz is not None:
        dt = dt.astimezone(tz)
    if dt.hour == 0 and dt.minute == 0:
        return "24:00"
    return f"{dt.hour}:{dt.minute:02d}"


def _fmt_date(ts, tz=None) -> str:
    dt = _parse_dt(ts)
    if dt is None:
        return "?"
    if tz is not None:
        dt = dt.astimezone(tz)
    return dt.strftime("%a %b %d")


def _fmt_vis(vis_sm: float | None) -> str:
    if vis_sm is None:
        return "?"
    return f"{vis_sm:g}"


# ------------------------------------------------------------------ #
# Notifier                                                            #
# ------------------------------------------------------------------ #

_RISK_CATEGORIES = {"MVFR", "IFR", "LIFR"}


class Notifier:
    def __init__(self, settings: Settings):
        self.webhook_url = settings.slack_webhook_url
        self.channel = settings.slack_channel
        self.mention_user_ids: list[str] = settings.slack_mention_user_ids

    def send_7day_outlook(
        self,
        airport: dict,
        metar: dict,
        taf: dict,
        classified_periods: list[dict],
        *,
        icing_advisory: bool = False,
        llm_summary: str = "",
    ):
        icao = airport["icao"]
        lines = []

        try:
            tz = ZoneInfo(airport.get("timezone") or "UTC")
        except ZoneInfoNotFoundError:
            tz = ZoneInfo("UTC")

        below_vfr = self._risk_within_72h(metar, taf, classified_periods)

        if self.mention_user_ids and below_vfr:
            mentions = " ".join(f"<@{uid}>" for uid in self.mention_user_ids)
            lines.append(f"{mentions} IMC/MVFR conditions predicted within the next 72 hours")

        lines.append(icao)
        if llm_summary:
            lines.append(llm_summary)

        sections = [
            [_SEPARATOR],
            self._metar_section(metar, tz, icing_advisory=icing_advisory),
            [_SEPARATOR],
            self._taf_section(taf, tz),
            [_SEPARATOR],
            self._longterm_section(classified_periods),
        ]
        lines += [line for section in sections for line in section]
        self._post("\n".join(lines))

    def _risk_within_72h(
        self, metar: dict, taf: dict, classified_periods: list[dict]
    ) -> bool:
        # Current METAR
        if metar:
            ceiling = ceiling_from_metar(metar)
            vis = visibility_to_sm(metar.get("visib"))
            if _flight_category(ceiling, vis) in _RISK_CATEGORIES:
                return True

        # TAF periods (already filtered to 24 h, so always within 72 h)
        for period in (taf.get("fcsts") or [] if taf else []):
            ceiling = ceiling_from_metar(period)
            vis = visibility_to_sm(period.get("visib"))
            if _flight_category(ceiling, vis) in _RISK_CATEGORIES:
                return True

        # Long-term periods within the next 3 calendar days
        cutoff = date.today() + timedelta(days=3)
        for p in classified_periods:
            try:
                period_date = date.fromisoformat(p["date_key"])
            except (ValueError, KeyError):
                continue
            if period_date < cutoff and p["category"] in _RISK_CATEGORIES:
                return True

        return False

    def send_message(self, text: str):
        self._post(text)

    # ---------------------------------------------------------------- #

    def _metar_section(self, metar: dict, tz=None, *, icing_advisory: bool = False) -> list[str]:
        if not metar:
            return ["METAR Observation", "(unavailable)"]

        ceiling = ceiling_from_metar(metar)
        vis = visibility_to_sm(metar.get("visib"))
        category = _flight_category(ceiling, vis)
        emoji = _CATEGORY_EMOJI.get(category, ":white_circle:")

        report_time = metar.get("reportTime") or metar.get("obsTime")
        dt = _parse_dt(report_time)
        local_dt = dt.astimezone(tz) if (dt and tz) else dt
        date_str = _fmt_date(report_time, tz)
        issued_str = _fmt_time(report_time, tz)
        if local_dt:
            exp = local_dt + timedelta(hours=1)
            expires_str = f"{exp.hour}:{exp.minute:02d}"
        else:
            expires_str = "?"

        header = f"{emoji} — {category}|{date_str}|issued-{issued_str}|expires-{expires_str}"

        clouds = _format_clouds(metar.get("clouds") or metar.get("sky") or [])
        temp = metar.get("temp")
        temp_str = f"{temp:g}" if temp is not None else "?"

        result = [
            "METAR Observation",
            header,
            f"Clouds: {clouds}|Visibility: {_fmt_vis(vis)} mi|Temp: {temp_str} °C",
        ]
        if icing_advisory:
            result.append(":snowflake: Icing advisory (AIRMET/SIGMET) in effect")
        return result

    def _taf_section(self, taf: dict, tz=None) -> list[str]:
        lines = ["TAF"]
        raw_periods = taf.get("fcsts") or [] if taf else []
        if not raw_periods:
            lines.append("(unavailable)")
            return lines

        now = datetime.now(tz=timezone.utc)
        cutoff = now + timedelta(hours=24)

        valid: list[tuple[dict, datetime, datetime]] = []
        for p in raw_periods:
            tf = _parse_dt(p.get("timeFrom"))
            tt = _parse_dt(p.get("timeTo"))
            if not tf or not tt:
                continue
            if tt <= now or tf >= cutoff:
                continue
            valid.append((p, tf, tt))

        if not valid:
            lines.append("(unavailable)")
            return lines

        non_vfr_lines: list[str] = []
        vfr_entries: list[tuple] = []

        for period, tf, tt in valid:
            ceiling = ceiling_from_metar(period)
            vis = visibility_to_sm(period.get("visib"))
            category = _flight_category(ceiling, vis)

            if category == "VFR":
                vfr_entries.append((period.get("timeFrom"), period.get("timeTo"), tf, tt))
            else:
                emoji = _CATEGORY_EMOJI.get(category, ":white_circle:")
                change = period.get("fcstChange") or period.get("changeIndicator")
                prefix = f"{_CHANGE_LABELS[change]} " if change in _CHANGE_LABELS else ""
                clouds = _format_clouds(period.get("clouds") or period.get("sky") or [])
                non_vfr_lines.append(
                    f"{emoji} {prefix}{_fmt_time(period.get('timeFrom'), tz)} to "
                    f"{_fmt_time(period.get('timeTo'), tz)} — {category}"
                    f" | Clouds: {clouds}, Visibility: {_fmt_vis(vis)} mi"
                )

        lines += non_vfr_lines

        if vfr_entries:
            earliest_raw = min(vfr_entries, key=lambda x: x[2])[0]
            latest_raw   = max(vfr_entries, key=lambda x: x[3])[1]
            lines.append(
                f"{_CATEGORY_EMOJI['VFR']} {_fmt_time(earliest_raw, tz)} to "
                f"{_fmt_time(latest_raw, tz)} — VFR (consolidated)"
            )

        return lines

    def _longterm_section(self, classified_periods: list[dict]) -> list[str]:
        lines = ["Long-term forecast"]
        today = date.today()
        for p in classified_periods:
            try:
                if date.fromisoformat(p["date_key"]) == today:
                    continue
            except (ValueError, KeyError):
                pass
            emoji = _CATEGORY_EMOJI.get(p["category"], ":white_circle:")
            temp_str = f"Hi: {p['high_temp_f']}°F" if p.get("high_temp_f") is not None else ""

            if p["category"] == "VFR":
                parts = [p["short_forecast"]]
                if temp_str:
                    parts.append(temp_str)
                lines.append(f"{emoji} {p['date_str']} — {' | '.join(parts)}")
            else:
                label = p["category"] + ("*" if p.get("potential") else "")
                lines.append(f"{emoji} {p['date_str']} — {label}")
                detail_parts = [p["short_forecast"]]
                if temp_str:
                    detail_parts.append(temp_str)
                # Show Min vis only for confirmed (non-potential) risk
                if p.get("min_vis_sm") is not None and not p.get("potential"):
                    detail_parts.append(f"Min vis: {p['min_vis_sm']:.1f} SM")
                if p.get("precip_keywords"):
                    detail_parts.append(", ".join(p["precip_keywords"]))
                lines.append(f"   {' | '.join(detail_parts)}")

        return lines

    # ---------------------------------------------------------------- #

    def _post(self, text: str):
        if not self.webhook_url:
            logger.warning("No Slack webhook configured — skipping notification")
            return
        try:
            resp = requests.post(
                self.webhook_url,
                json={"text": text, "channel": self.channel},
                timeout=10,
            )
            resp.raise_for_status()
        except requests.RequestException:
            logger.exception("Failed to send Slack notification")
