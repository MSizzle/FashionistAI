"""
User style profile management.
"""
from src.wardrobe.database import get_or_create_profile, update_profile

STYLE_MODES = [
    "classic", "minimal", "preppy", "smart casual",
    "streetwear", "relaxed", "elevated casual", "business casual",
]

ADVENTURE_LEVELS = {
    "safe": "Stick to reliable, flattering combinations",
    "balanced": "Mostly safe with occasional interesting choices",
    "adventurous": "Push boundaries and try bold combinations",
}


async def get_profile(user_id: int) -> dict:
    return await get_or_create_profile(user_id)


async def set_location(user_id: int, location: str, lat: float = None, lon: float = None) -> None:
    updates = {"location": location}
    if lat is not None:
        updates["latitude"] = lat
    if lon is not None:
        updates["longitude"] = lon
    await update_profile(user_id, updates)


async def set_color_palette(user_id: int, palette: list[str], avoid: list[str] = None) -> None:
    updates = {"color_palette": palette}
    if avoid is not None:
        updates["colors_to_avoid"] = avoid
    await update_profile(user_id, updates)


async def set_style_modes(user_id: int, modes: list[str]) -> None:
    await update_profile(user_id, {"style_modes": modes})


async def set_output_preference(user_id: int, preference: str) -> None:
    """preference: 'single' or 'triple'"""
    await update_profile(user_id, {"output_preference": preference})


async def set_reference_photo(user_id: int, photo_path: str) -> None:
    await update_profile(user_id, {"reference_photo_path": photo_path})


async def set_weather_preferences(
    user_id: int,
    jacket_threshold_f: float = None,
    umbrella_rain_prob: float = None,
    runs_warm: bool = None,
) -> None:
    updates = {}
    if jacket_threshold_f is not None:
        updates["jacket_threshold_f"] = jacket_threshold_f
    if umbrella_rain_prob is not None:
        updates["umbrella_rain_prob"] = umbrella_rain_prob
    if runs_warm is not None:
        updates["runs_warm"] = int(runs_warm)
    if updates:
        await update_profile(user_id, updates)


async def set_adventure_level(user_id: int, level: str) -> None:
    """level: 'safe', 'balanced', or 'adventurous'"""
    await update_profile(user_id, {"adventure_level": level})


def format_profile_summary(profile: dict) -> str:
    lines = ["*Your Style Profile*\n"]

    location = profile.get("location") or "Not set"
    lines.append(f"📍 Location: {location}")

    palette = profile.get("color_palette") or []
    if palette:
        lines.append(f"🎨 Flattering colors: {', '.join(palette)}")
    else:
        lines.append("🎨 Color palette: Not set")

    avoid = profile.get("colors_to_avoid") or []
    if avoid:
        lines.append(f"🚫 Colors to avoid: {', '.join(avoid)}")

    modes = profile.get("style_modes") or []
    if modes:
        lines.append(f"👔 Style: {', '.join(modes)}")

    adventure = profile.get("adventure_level", "balanced")
    lines.append(f"🎲 Outfit style: {adventure.title()} — {ADVENTURE_LEVELS.get(adventure, '')}")

    output = profile.get("output_preference", "single")
    lines.append(f"👗 Recommendations: {'1 best outfit' if output == 'single' else 'Top 3 outfits'}")

    jacket_t = profile.get("jacket_threshold_f", 59.0)
    runs_warm = bool(profile.get("runs_warm", 0))
    lines.append(f"🧥 Jacket threshold: {jacket_t:.0f}°F feels-like {'(you run warm)' if runs_warm else ''}")

    rain = int(float(profile.get("umbrella_rain_prob", 0.4)) * 100)
    lines.append(f"☂️ Umbrella suggestion: at {rain}% rain probability")

    return "\n".join(lines)
