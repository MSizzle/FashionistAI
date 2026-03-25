"""
Data models for wardrobe items, outfits, and related structures.
"""
from dataclasses import dataclass, field
from typing import Optional
from datetime import date


@dataclass
class WardrobeItem:
    item_id: str
    user_id: int
    image_path: str
    category: str                          # tops, bottoms, outerwear, shoes, accessories
    subcategory: str                       # t-shirt, jeans, overcoat, etc.
    primary_color: str
    secondary_color: Optional[str]
    pattern: str                           # solid, striped, checked, floral, etc.
    material: str                          # cotton, wool, linen, etc.
    warmth_score: int                      # 1 (thin/summer) – 5 (heavy/winter)
    thickness: str                         # lightweight, medium, heavy
    formality_score: int                   # 1 (casual) – 5 (formal)
    fit_silhouette: str                    # slim, regular, relaxed, oversized
    seasonality: str                       # all-season, spring/summer, fall/winter
    style_tags: list[str] = field(default_factory=list)
    layering_compatibility: str = "yes"    # yes, inner-only, outer-only
    palette_compatible: bool = True
    waterproof: bool = False
    standout_details: str = ""
    user_rating: Optional[int] = None     # 1–5 stars
    wear_count: int = 0
    last_worn: Optional[date] = None
    nickname: Optional[str] = None        # user-given name for the item

    @property
    def display_name(self) -> str:
        if self.nickname:
            return self.nickname
        parts = []
        if self.primary_color:
            parts.append(self.primary_color)
        parts.append(self.subcategory)
        return " ".join(parts).title()

    def to_dict(self) -> dict:
        return {
            "item_id": self.item_id,
            "user_id": self.user_id,
            "image_path": self.image_path,
            "category": self.category,
            "subcategory": self.subcategory,
            "primary_color": self.primary_color,
            "secondary_color": self.secondary_color,
            "pattern": self.pattern,
            "material": self.material,
            "warmth_score": self.warmth_score,
            "thickness": self.thickness,
            "formality_score": self.formality_score,
            "fit_silhouette": self.fit_silhouette,
            "seasonality": self.seasonality,
            "style_tags": self.style_tags,
            "layering_compatibility": self.layering_compatibility,
            "palette_compatible": self.palette_compatible,
            "waterproof": self.waterproof,
            "standout_details": self.standout_details,
            "user_rating": self.user_rating,
            "wear_count": self.wear_count,
            "last_worn": self.last_worn.isoformat() if self.last_worn else None,
            "nickname": self.nickname,
        }


@dataclass
class Outfit:
    top: WardrobeItem
    bottom: WardrobeItem
    outerwear: Optional[WardrobeItem] = None
    shoes: Optional[WardrobeItem] = None
    accessory: Optional[WardrobeItem] = None
    umbrella_recommended: bool = False
    score: float = 0.0
    reasoning: str = ""
    label: str = ""   # "Best overall", "Safest / warmest", "Most stylish"

    @property
    def items(self) -> list[WardrobeItem]:
        result = [self.top, self.bottom]
        if self.outerwear:
            result.append(self.outerwear)
        if self.shoes:
            result.append(self.shoes)
        if self.accessory:
            result.append(self.accessory)
        return result

    def format_for_display(self) -> str:
        lines = []
        if self.label:
            lines.append(f"*{self.label}*")
        lines.append(f"• Top: {self.top.display_name}")
        lines.append(f"• Bottom: {self.bottom.display_name}")
        if self.outerwear:
            lines.append(f"• Outerwear: {self.outerwear.display_name}")
        if self.shoes:
            lines.append(f"• Shoes: {self.shoes.display_name}")
        if self.accessory:
            lines.append(f"• Accessory: {self.accessory.display_name}")
        if self.umbrella_recommended:
            lines.append("• Umbrella: Recommended ☂️")
        if self.reasoning:
            lines.append(f"\n_{self.reasoning}_")
        return "\n".join(lines)


@dataclass
class WeatherContext:
    location: str
    temp_f: float
    feels_like_f: float
    condition: str          # clear, clouds, rain, drizzle, snow, etc.
    rain_prob: float        # 0.0 – 1.0
    wind_mph: float
    humidity_pct: int
    is_daytime: bool = True

    @property
    def temp_band(self) -> str:
        t = self.feels_like_f
        if t < 41:          # <41°F / 5°C
            return "very_cold"
        elif t < 54:        # 41–54°F / 5–12°C
            return "cold"
        elif t < 64:        # 54–64°F / 12–18°C
            return "cool"
        elif t < 75:        # 64–75°F / 18–24°C
            return "mild"
        elif t < 84:        # 75–84°F / 24–29°C
            return "warm"
        else:
            return "hot"

    def format_summary(self) -> str:
        emoji = {
            "clear": "☀️", "clouds": "☁️", "rain": "🌧️",
            "drizzle": "🌦️", "snow": "❄️", "thunderstorm": "⛈️",
            "mist": "🌫️", "fog": "🌫️",
        }.get(self.condition.lower(), "🌤️")
        return (
            f"{emoji} {self.location}: {self.temp_f:.0f}°F "
            f"(feels like {self.feels_like_f:.0f}°F), "
            f"{self.condition}, {self.humidity_pct}% humidity, "
            f"wind {self.wind_mph:.0f} mph"
            + (f", {int(self.rain_prob * 100)}% rain chance" if self.rain_prob > 0.1 else "")
        )
