"""
Recommendation engine.

Pipeline:
1. Rule-based weather filtering (hard constraints)
2. Heuristic scoring → take top N candidates
3. Claude AI ranking → style + palette refinement
4. Attach outerwear / shoes / umbrella note
5. Return 1 or 3 outfit options

This hybrid approach combines practical weather rules with
AI fashion taste for the best results.
"""
import json
import base64
from pathlib import Path

import anthropic

from config import (
    ANTHROPIC_API_KEY, CLAUDE_MODEL,
    MAX_CANDIDATE_TOPS, MAX_CANDIDATE_BOTTOMS, MAX_CANDIDATES_FOR_AI_RANKING,
)
from src.wardrobe.models import WardrobeItem, Outfit, WeatherContext
from src.wardrobe.database import get_wardrobe_items, get_recent_outfits
from src.recommendation.filters import filter_by_weather, filter_outerwear, needs_umbrella
from src.recommendation.scorer import heuristic_score


_client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

_RANKER_SYSTEM = """You are an elite personal stylist with impeccable taste.
You excel at creating outfits that are:
1. Fashionable and visually attractive
2. Weather-appropriate
3. Harmonious in color and proportion
4. Matched to the wearer's personal palette and style preferences

Return only valid JSON. No explanation outside the JSON."""


def _build_outfit_description(outfit: Outfit) -> str:
    parts = [
        f"Top: {outfit.top.display_name} ({outfit.top.primary_color} {outfit.top.material} {outfit.top.subcategory}, pattern: {outfit.top.pattern}, formality: {outfit.top.formality_score}/5, palette-compatible: {outfit.top.palette_compatible})",
        f"Bottom: {outfit.bottom.display_name} ({outfit.bottom.primary_color} {outfit.bottom.material} {outfit.bottom.subcategory}, pattern: {outfit.bottom.pattern}, formality: {outfit.bottom.formality_score}/5, palette-compatible: {outfit.bottom.palette_compatible})",
    ]
    if outfit.outerwear:
        ow = outfit.outerwear
        parts.append(f"Outerwear: {ow.display_name} ({ow.primary_color} {ow.material} {ow.subcategory})")
    return " | ".join(parts)


def _load_image_base64(path: str) -> tuple[str, str] | None:
    """Load image as (base64_data, media_type) or None if file missing."""
    p = Path(path)
    if not p.exists():
        return None
    suffix = p.suffix.lower()
    media_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    media_type = media_map.get(suffix, "image/jpeg")
    with open(p, "rb") as f:
        data = base64.standard_b64encode(f.read()).decode("utf-8")
    return data, media_type


async def _ai_rank_outfits(
    candidates: list[Outfit],
    weather: WeatherContext,
    profile: dict,
    n: int,
) -> list[Outfit]:
    """
    Ask Claude to rank/select the best outfits from candidates.
    Returns n outfits with reasoning attached.
    """
    if not candidates:
        return []

    palette = profile.get("color_palette") or []
    avoid = profile.get("colors_to_avoid") or []
    style_modes = profile.get("style_modes") or ["smart casual"]
    adventure = profile.get("adventure_level", "balanced")

    # Build outfit descriptions for AI
    outfit_list = []
    for i, o in enumerate(candidates):
        outfit_list.append({
            "index": i,
            "description": _build_outfit_description(o),
            "heuristic_score": o.score,
        })

    prompt = f"""Weather: {weather.format_summary()}
Temperature band: {weather.temp_band.replace('_', ' ')}

User's flattering color palette: {', '.join(palette) if palette else 'not specified'}
Colors to avoid: {', '.join(avoid) if avoid else 'none'}
Preferred style: {', '.join(style_modes)}
Outfit adventure level: {adventure}

Candidate outfits:
{json.dumps(outfit_list, indent=2)}

Select the {n} best outfit(s) from these candidates. Prioritise:
1. (40%) Fashion and attractiveness — what looks genuinely stylish
2. (35%) Weather appropriateness for {weather.temp_band.replace('_', ' ')} conditions
3. (15%) Compatibility with the user's color palette
4. (10%) Variety (prefer outfits that haven't been worn recently)

Return ONLY a JSON array of {n} objects, each with:
{{
  "index": <original index from candidates>,
  "label": "Best overall" | "Safest / warmest" | "Most stylish",
  "reasoning": "2–3 sentence explanation of why this outfit works"
}}

If n=1, return one object. Labels:
- If n=1: use "Best overall"
- If n=3: assign each a distinct label (Best overall, Safest / warmest, Most stylish)"""

    response = await _client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        thinking={"type": "adaptive"},
        system=_RANKER_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )

    text = next((b.text for b in response.content if b.type == "text"), "[]")
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    text = text.strip()

    try:
        selections = json.loads(text)
        if isinstance(selections, dict):
            selections = [selections]
    except json.JSONDecodeError:
        # Fallback: return top n by heuristic score
        return candidates[:n]

    ranked = []
    for sel in selections[:n]:
        idx = sel.get("index", 0)
        if 0 <= idx < len(candidates):
            outfit = candidates[idx]
            outfit.label = sel.get("label", "")
            outfit.reasoning = sel.get("reasoning", "")
            ranked.append(outfit)

    return ranked


def _select_shoes(
    shoe_items: list[WardrobeItem],
    outfit: Outfit,
    weather: WeatherContext,
) -> WardrobeItem | None:
    """Pick the most suitable shoes for the outfit and weather."""
    if not shoe_items:
        return None

    scored = []
    for shoe in shoe_items:
        score = 0.0
        # Formality match
        avg_formality = (outfit.top.formality_score + outfit.bottom.formality_score) / 2
        score += max(0, 1.0 - abs(shoe.formality_score - avg_formality) * 0.3)
        # Palette compatibility
        if shoe.palette_compatible:
            score += 0.3
        # Weather: prefer waterproof or closed shoes when rain/cold
        if weather.rain_prob > 0.3 or weather.temp_band in ("very_cold", "cold"):
            if shoe.waterproof or shoe.subcategory in ("boots", "chelsea boots"):
                score += 0.4
            if shoe.subcategory in ("sandals", "loafers"):
                score -= 0.2
        scored.append((score, shoe))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1] if scored else None


async def recommend(user_id: int, n: int = 1) -> tuple[list[Outfit], WeatherContext]:
    """
    Main entry point. Returns (outfits, weather).
    n: 1 for single best, 3 for top three.
    """
    from src.weather.service import get_weather_for_user
    from src.profile.manager import get_profile

    profile = await get_profile(user_id)
    weather = await get_weather_for_user(profile)

    # Fetch all wardrobe items by category
    all_items = await get_wardrobe_items(user_id)
    by_category: dict[str, list[WardrobeItem]] = {}
    for item in all_items:
        by_category.setdefault(item.category, []).append(item)

    tops_pool = filter_by_weather(by_category.get("tops", []), weather, "tops")
    bottoms_pool = filter_by_weather(by_category.get("bottoms", []), weather, "bottoms")
    outerwear_pool = filter_outerwear(by_category.get("outerwear", []), weather, profile)
    shoe_pool = by_category.get("shoes", [])

    if not tops_pool:
        raise ValueError("No suitable tops found for today's weather. Add more items or check your wardrobe.")
    if not bottoms_pool:
        raise ValueError("No suitable bottoms found for today's weather.")

    # Limit pool size for candidate generation
    tops_pool = tops_pool[:MAX_CANDIDATE_TOPS]
    bottoms_pool = bottoms_pool[:MAX_CANDIDATE_BOTTOMS]

    # Generate candidates (all top × bottom combos)
    candidates: list[Outfit] = []
    for top in tops_pool:
        for bottom in bottoms_pool:
            outfit = Outfit(top=top, bottom=bottom)
            outfit.score = heuristic_score(outfit, weather)
            candidates.append(outfit)

    # Sort by heuristic score, take top N for AI ranking
    candidates.sort(key=lambda o: o.score, reverse=True)
    top_candidates = candidates[:MAX_CANDIDATES_FOR_AI_RANKING]

    # AI ranking
    ai_n = max(n, 3) if n == 3 else n  # ask for 3 to have labels
    ranked = await _ai_rank_outfits(top_candidates, weather, profile, n)

    # Attach outerwear, shoes, umbrella
    umbrella = needs_umbrella(weather, profile)
    for outfit in ranked:
        if outerwear_pool:
            # Select lightest appropriate outerwear unless cold
            if weather.temp_band in ("very_cold", "cold"):
                outfit.outerwear = max(outerwear_pool, key=lambda x: x.warmth_score)
            else:
                outfit.outerwear = min(outerwear_pool, key=lambda x: x.warmth_score)
        outfit.umbrella_recommended = umbrella
        outfit.shoes = _select_shoes(shoe_pool, outfit, weather)

    # Fallback if AI returned empty
    if not ranked and candidates:
        ranked = candidates[:n]
        for i, o in enumerate(ranked):
            labels = ["Best overall", "Safest / warmest", "Most stylish"]
            o.label = labels[i] if i < len(labels) else "Outfit option"
            o.reasoning = "Selected based on weather and wardrobe compatibility."

    return ranked, weather
