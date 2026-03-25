"""
Rule-based filters — remove items that are practically unsuitable for the weather.
These are hard constraints; AI ranking handles style within the filtered set.
"""
from src.wardrobe.models import WardrobeItem, WeatherContext


# Temperature band → minimum warmth score for tops/bottoms to be considered
_TEMP_MIN_WARMTH: dict[str, int] = {
    "very_cold": 4,   # <41°F → heavy knits, wool
    "cold":      3,   # 41–54°F → medium-heavy
    "cool":      2,   # 54–64°F → light layers fine
    "mild":      1,   # 64–75°F → anything goes
    "warm":      1,
    "hot":       1,
}

# Temperature band → maximum warmth score (prevents heavy items on hot days)
_TEMP_MAX_WARMTH: dict[str, int] = {
    "very_cold": 5,
    "cold":      5,
    "cool":      4,
    "mild":      4,
    "warm":      3,
    "hot":       2,
}

# Seasonality exclusions
_BAND_EXCLUDE_SEASONALITY: dict[str, list[str]] = {
    "very_cold": ["spring-summer", "summer-only"],
    "cold":      ["summer-only"],
    "cool":      ["summer-only"],
    "mild":      [],
    "warm":      ["winter-only"],
    "hot":       ["fall-winter", "winter-only"],
}


def filter_by_weather(
    items: list[WardrobeItem],
    weather: WeatherContext,
    category: str,
) -> list[WardrobeItem]:
    """
    Return only items suitable for the given weather band.
    category is used to allow different logic for outerwear vs tops/bottoms.
    """
    band = weather.temp_band
    min_w = _TEMP_MIN_WARMTH.get(band, 1)
    max_w = _TEMP_MAX_WARMTH.get(band, 5)
    excluded_seasons = _BAND_EXCLUDE_SEASONALITY.get(band, [])

    filtered = []
    for item in items:
        if item.category != category:
            continue
        # Warmth gate
        if item.warmth_score < min_w or item.warmth_score > max_w:
            continue
        # Seasonality gate
        if item.seasonality in excluded_seasons:
            continue
        # Rain suitability: don't include fragile items (e.g. suede) when raining
        if weather.rain_prob > 0.5 and not item.waterproof:
            # Only exclude suede/leather for rain — not all non-waterproof items
            if any(m in item.material.lower() for m in ("suede", "leather")) and category != "outerwear":
                continue
        filtered.append(item)

    return filtered


def filter_outerwear(
    outerwear_items: list[WardrobeItem],
    weather: WeatherContext,
    profile: dict,
) -> list[WardrobeItem]:
    """Return outerwear options appropriate for the conditions."""
    jacket_threshold = float(profile.get("jacket_threshold_f", 59.0))
    runs_warm = bool(profile.get("runs_warm", False))

    # Adjust threshold for people who run warm
    if runs_warm:
        jacket_threshold -= 5  # ~3°C equivalent in °F

    band = weather.temp_band
    needs_outerwear = (
        weather.feels_like_f < jacket_threshold
        or weather.wind_mph > 15
        or weather.rain_prob > 0.3
        or band in ("very_cold", "cold")
    )

    if not needs_outerwear:
        return []

    # Filter to appropriate weight
    min_w = _TEMP_MIN_WARMTH.get(band, 1)
    result = []
    for item in outerwear_items:
        if item.category != "outerwear":
            continue
        if item.warmth_score < max(1, min_w - 1):
            continue
        if item.seasonality in _BAND_EXCLUDE_SEASONALITY.get(band, []):
            continue
        # Prefer waterproof when rain is expected
        if weather.rain_prob > 0.4 and not item.waterproof:
            item._rain_penalty = True  # soft penalty, not exclusion
        result.append(item)

    return result


def needs_umbrella(weather: WeatherContext, profile: dict) -> bool:
    threshold = float(profile.get("umbrella_rain_prob", 0.4))
    return (
        weather.rain_prob >= threshold
        or weather.condition in ("rain", "drizzle", "thunderstorm")
    )
