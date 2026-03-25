"""
Wardrobe ingestion pipeline.
Uses Claude vision to analyse a clothing photo and extract structured attributes.
"""
import base64
import json
import uuid
from pathlib import Path

import anthropic

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, IMAGES_DIR
from src.wardrobe.models import WardrobeItem


_client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

_ANALYSIS_SYSTEM = """You are an expert fashion analyst and personal stylist with deep knowledge of:
- Clothing categories, subcategories, and fabric types
- Color theory and color palettes
- Fashion style taxonomies (classic, preppy, streetwear, minimal, smart casual, etc.)
- Garment warmth, layering, and seasonality
- Formality levels and dress codes

When given an image of a clothing item, you return a precise JSON analysis.
Only return valid JSON, no other text."""

_ANALYSIS_PROMPT = """Analyse this clothing item image and return ONLY a JSON object with exactly these fields:

{
  "category": "tops|bottoms|outerwear|shoes|accessories",
  "subcategory": "e.g. t-shirt, oxford shirt, linen shirt, sweater, hoodie, polo, chinos, jeans, wool trousers, shorts, rain jacket, overcoat, trench coat, blazer, sneakers, loafers, boots, sandals, belt, scarf, hat, bag",
  "primary_color": "specific color name e.g. navy, camel, charcoal, forest green, burgundy, white, black, cream, light blue",
  "secondary_color": "second color if pattern/multicolor, else null",
  "pattern": "solid|striped|checked|plaid|floral|geometric|abstract|camouflage|tie-dye|animal-print|textured",
  "material": "e.g. cotton, wool, linen, cashmere, polyester, denim, leather, suede, silk, merino wool, technical fabric",
  "warmth_score": 1 to 5 (1=very light/summer, 2=light, 3=medium, 4=warm, 5=very warm/winter),
  "thickness": "lightweight|medium|heavy",
  "formality_score": 1 to 5 (1=very casual/loungewear, 2=casual, 3=smart casual, 4=business casual, 5=formal),
  "fit_silhouette": "slim|regular|relaxed|oversized|fitted|tailored",
  "seasonality": "all-season|spring-summer|fall-winter|summer-only|winter-only",
  "style_tags": ["array", "of", "style", "descriptors", "e.g. classic, preppy, minimalist, streetwear, athleisure, workwear, coastal, boho"],
  "layering_compatibility": "both|inner-only|outer-only|standalone",
  "waterproof": true or false,
  "standout_details": "brief description of notable features: collar type, buttons, pockets, distressing, embroidery, branding, etc.",
  "suggested_nickname": "a short memorable name e.g. Navy Merino Crew, White Oxford, Stone Chinos"
}

Be precise and specific. Use accurate color names. Assess warmth and formality realistically."""


async def analyse_clothing_image(image_path: str, user_color_palette: list[str] = None) -> dict:
    """Send image to Claude Vision and get structured clothing analysis."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    with open(path, "rb") as f:
        image_data = base64.standard_b64encode(f.read()).decode("utf-8")

    # Detect media type
    suffix = path.suffix.lower()
    media_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    media_type = media_map.get(suffix, "image/jpeg")

    palette_note = ""
    if user_color_palette:
        palette_note = f"\n\nUser's flattering color palette: {', '.join(user_color_palette)}. Also note whether this item is compatible with that palette by setting a 'palette_compatible' boolean field."

    response = await _client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=_ANALYSIS_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_data,
                        },
                    },
                    {"type": "text", "text": _ANALYSIS_PROMPT + palette_note},
                ],
            }
        ],
    )

    text = next((b.text for b in response.content if b.type == "text"), "{}")
    # Strip markdown code fences if present
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    text = text.strip()

    return json.loads(text)


async def ingest_clothing_item(
    user_id: int,
    image_bytes: bytes,
    filename: str,
    user_color_palette: list[str] = None,
) -> WardrobeItem:
    """Save image, analyse it, and return a populated WardrobeItem."""
    item_id = str(uuid.uuid4())

    # Save image
    suffix = Path(filename).suffix or ".jpg"
    save_path = IMAGES_DIR / f"{item_id}{suffix}"
    with open(save_path, "wb") as f:
        f.write(image_bytes)

    # Analyse with Claude
    analysis = await analyse_clothing_image(str(save_path), user_color_palette)

    palette_compatible = analysis.get("palette_compatible", True)
    if user_color_palette:
        # If Claude didn't return this field, estimate by color name match
        if "palette_compatible" not in analysis:
            item_color = analysis.get("primary_color", "").lower()
            palette_compatible = any(
                item_color in p.lower() or p.lower() in item_color
                for p in user_color_palette
            )

    item = WardrobeItem(
        item_id=item_id,
        user_id=user_id,
        image_path=str(save_path),
        category=analysis.get("category", "tops"),
        subcategory=analysis.get("subcategory", "unknown"),
        primary_color=analysis.get("primary_color", "unknown"),
        secondary_color=analysis.get("secondary_color"),
        pattern=analysis.get("pattern", "solid"),
        material=analysis.get("material", "unknown"),
        warmth_score=int(analysis.get("warmth_score", 3)),
        thickness=analysis.get("thickness", "medium"),
        formality_score=int(analysis.get("formality_score", 2)),
        fit_silhouette=analysis.get("fit_silhouette", "regular"),
        seasonality=analysis.get("seasonality", "all-season"),
        style_tags=analysis.get("style_tags", []),
        layering_compatibility=analysis.get("layering_compatibility", "both"),
        palette_compatible=palette_compatible,
        waterproof=bool(analysis.get("waterproof", False)),
        standout_details=analysis.get("standout_details", ""),
        nickname=analysis.get("suggested_nickname"),
    )

    return item
