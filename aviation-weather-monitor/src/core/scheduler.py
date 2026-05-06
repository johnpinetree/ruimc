import logging
from apscheduler.schedulers.blocking import BlockingScheduler
from config.settings import Settings
from src.core.notifier import Notifier
from src.core.llm_client import LLMClient
from src.scrapers.avwx import AVWXScraper
from src.scrapers.noaa import NOAAScraper
from src.scrapers.airmet_sigmet import AirmetSigmetScraper
from src.analyzers.imc_detector import IMCDetector
from src.analyzers.llm_analyzer import LLMAnalyzer

logger = logging.getLogger(__name__)


def run_weather_check(settings: Settings):
    logger.info("Starting weather check cycle")
    notifier = Notifier(settings)
    avwx = AVWXScraper(settings)
    noaa = NOAAScraper(settings)
    airmet_sigmet = AirmetSigmetScraper(settings)
    detector = IMCDetector()
    llm_analyzer = LLMAnalyzer(LLMClient(settings))

    for airport in settings.airports:
        icao = airport["icao"]
        try:
            metar = avwx.get_metar(icao)
            taf = avwx.get_taf(icao)
            forecast = noaa.get_forecast(airport)
            daily_min_vis = noaa.get_daily_min_visibility(airport)

            classified = detector.classify_nws_periods(forecast, daily_min_vis)
            current_alerts = detector.check(airport, metar, taf)
            icing_advisory = airmet_sigmet.has_icing_advisory(airport)

            llm_summary = llm_analyzer.summarize(
                airport, metar, taf, classified, current_alerts,
                icing_advisory=icing_advisory,
            )

            longterm_risk = any(
                p["category"] in ("MVFR", "IFR", "LIFR") for p in classified
            )
            has_risk = bool(current_alerts) or longterm_risk

            notifier.send_7day_outlook(
                airport, metar, taf, classified,
                icing_advisory=icing_advisory,
                llm_summary=llm_summary,
            )
            if not has_risk:
                logger.info("%s: no IMC/MVFR risk detected", icao)

        except Exception:
            logger.exception("Error processing airport %s", icao)


def start_scheduler(settings: Settings):
    scheduler = BlockingScheduler()

    for i, time_str in enumerate(settings.schedule_times):
        hour, minute = time_str.split(":")
        scheduler.add_job(
            run_weather_check,
            trigger="cron",
            hour=int(hour),
            minute=int(minute),
            args=[settings],
            id=f"weather_check_{i}",
            replace_existing=True,
        )

    times_formatted = ", ".join(settings.schedule_times)
    logger.info("Scheduler started — scheduled to run at: %s", times_formatted)

    run_weather_check(settings)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")
