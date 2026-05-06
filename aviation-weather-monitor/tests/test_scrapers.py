from src.scrapers.parser import ceiling_from_metar, visibility_to_sm


def test_ceiling_bkn():
    metar = {"sky": [{"cover": "BKN", "base": 1200}]}
    assert ceiling_from_metar(metar) == 1200


def test_ceiling_picks_lowest():
    metar = {"sky": [{"cover": "BKN", "base": 2500}, {"cover": "OVC", "base": 900}]}
    assert ceiling_from_metar(metar) == 900


def test_ceiling_sct_ignored():
    metar = {"sky": [{"cover": "SCT", "base": 1500}]}
    assert ceiling_from_metar(metar) is None


def test_visibility_float():
    assert visibility_to_sm(6.0) == 6.0


def test_visibility_string():
    assert visibility_to_sm("1 3/4") is None  # fraction strings not parsed yet


def test_visibility_plus():
    assert visibility_to_sm("6+") == 6.0
