"""
Heuristic scorer for candidate outfits.
Used to pre-rank candidates before the more expensive AI ranking step.
"""
from datetime import date
from src.wardrobe.models import WardrobeItem, Outfit, WeatherContext
from config import WEIGHT_STYLE, WEIGHT_WEATHER, WEIGHT_PALETTE, WEIGHT_ROTATION


def score_weather_fit(outfit: Outfit, weather: WeatherContext) -> float:
    """0–1 score: how well does combined warmth match weather needs?"""
    band = weather.temp_band
    target: dict[str, float] = {
        "very_cold": 4.5,
        "cold":      3.5,
        "cool":      2.8,
        "mild":      2.2,
        "warm":      1.8,
        "hot":       1.3,
    }
    target_warmth = target.get(band, 2.5)
    combined = (outfit.top.warmth_score + outfit.bottom.warmth_score) / 2
    deviation = abs(combined - target_warmth)
    score = max(0.0, 1.0 - (deviation / 2.0))
    return score


def score_color_harmony(top: WardrobeItem, bottom: WardrobeItem) -> float:
    """
    Simple heuristic color harmony.
    Full color theory is delegated to Claude; this is a fast pre-filter.
    """
    # Neutral + anything = high score
    neutrals = {"white", "black", "grey", "gray", "navy", "beige", "cream", "camel",
                "charcoal", "tan", "khaki", "stone", "off-white"}

    top_c = top.primary_color.lower()
    bot_c = bottom.primary_color.lower()

    if top_c in neutrals or bot_c in neutrals:
        return 0.85
    # Both patterned = lower score
    if top.pattern != "solid" and bottom.pattern != "solid":
        return 0.50
    # Monochromatic (same color family) — can look good
    if top_c == bot_c:
        return 0.70
    return 0.65


def score_palette_compatibility(outfit: Outfit) -> float:
    """0–1: are the items compatible with user's color palette?"""
    items = [outfit.top, outfit.bottom]
    if outfit.outerwear:
        items.append(outfit.outerwear)
    compatible = sum(1 for i in items if i.palette_compatible)
    return compatible / len(items)


def score_formality_alignment(top: WardrobeItem, bottom: WardrobeItem) -> float:
    """Penalise large formality mismatches."""
    diff = abs(top.formality_score - bottom.formality_score)
    return max(0.0, 1.0 - diff * 0.25)


def score_rotation(outfit: Outfit) -> float:
    """
    Reward items that haven't been worn recently to encourage variety.
    Items worn longer ago (or never) score higher.
    """
    today = date.today()
    scores = []
    for item in [outfit.top, outfit.bottom]:
        if item.last_worn is None:
            scores.append(1.0)
        else:
            days_since = (today - item.last_worn).days
            # Max novelty after 14 days
            scores.append(min(1.0, days_since / 14.0))
    return sum(scores) / len(scores)


def heuristic_score(outfit: Outfit, weather: WeatherContext) -> float:
    """
    Combined heuristic score (0–1).
    Style weight uses colour harmony + formality as a proxy (AI will refine).
    """
    weather_score = score_weather_fit(outfit, weather)
    style_proxy = (
        score_color_harmony(outfit.top, outfit.bottom) * 0.6
        + score_formality_alignment(outfit.top, outfit.bottom) * 0.4
    )
    palette_score = score_palette_compatibility(outfit)
    rotation_score = score_rotation(outfit)

    total = (
        WEIGHT_STYLE * style_proxy
        + WEIGHT_WEATHER * weather_score
        + WEIGHT_PALETTE * palette_score
        + WEIGHT_ROTATION * rotation_score
    )
    return round(total, 4)
