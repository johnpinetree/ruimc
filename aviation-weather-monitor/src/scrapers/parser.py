"""
Shared parsing helpers: unit conversions and METAR field extraction.
Airport coordinates live in config/airports.yaml.
"""


def visibility_to_sm(raw_vis) -> float | None:
    """Convert a raw visibility value (statute miles string or float) to float SM."""
    if raw_vis is None:
        return None
    try:
        return float(str(raw_vis).replace("+", "").strip())
    except ValueError:
        return None


def ceiling_from_metar(metar: dict) -> int | None:
    """
    Return the lowest ceiling layer in feet AGL from a parsed METAR dict.
    Ceiling layers are BKN (broken) or OVC (overcast).
    aviationweather.gov returns sky cover in metar['sky'] as a list of
    {'cover': 'BKN', 'base': 2500, ...} objects.
    """
    sky = metar.get("clouds") or metar.get("sky") or []
    ceiling_layers = [
        layer["base"]
        for layer in sky
        if layer.get("cover") in ("BKN", "OVC") and layer.get("base") is not None
    ]
    return min(ceiling_layers) if ceiling_layers else None
