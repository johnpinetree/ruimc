import pytest
from src.analyzers.imc_detector import IMCDetector

AIRPORT = {"icao": "KTEST", "ceiling_ft": 1000, "visibility_sm": 3.0}


def make_metar(ceiling_ft=None, cover="BKN", vis_sm=10.0):
    sky = [{"cover": cover, "base": ceiling_ft}] if ceiling_ft is not None else []
    return {"sky": sky, "visib": vis_sm}


def test_clear_conditions_no_alert():
    detector = IMCDetector()
    metar = make_metar(ceiling_ft=3000, vis_sm=10.0)
    alerts = detector.check(AIRPORT, metar, {})
    assert alerts == []


def test_low_ceiling_triggers_alert():
    detector = IMCDetector()
    metar = make_metar(ceiling_ft=800, vis_sm=10.0)
    alerts = detector.check(AIRPORT, metar, {})
    assert any("ceiling" in a.lower() for a in alerts)


def test_low_visibility_triggers_alert():
    detector = IMCDetector()
    metar = make_metar(ceiling_ft=3000, vis_sm=1.5)
    alerts = detector.check(AIRPORT, metar, {})
    assert any("visibility" in a.lower() for a in alerts)


def test_sct_layer_not_ceiling():
    detector = IMCDetector()
    metar = make_metar(ceiling_ft=500, cover="SCT", vis_sm=10.0)
    alerts = detector.check(AIRPORT, metar, {})
    assert alerts == []
