"""
Image generation layer.

Two modes:
  1. Virtual try-on  — uses Replicate IDM-VTON to dress the user in the outfit.
     Requires REPLICATE_API_TOKEN and a saved reference photo of the user.
     Top and bottom are applied sequentially (top first, then bottom on the result).

  2. Flat-lay collage — PIL composite of the clothing item photos.
     Always available as a fallback when no reference photo / Replicate token exists.
"""
import io
import logging
import tempfile
from pathlib import Path
from typing import Optional

import httpx
from PIL import Image, ImageDraw, ImageFont

from src.wardrobe.models import Outfit

logger = logging.getLogger(__name__)

# Replicate IDM-VTON model
_TRYON_MODEL = "yisol/idm-vton"


# ─── Virtual Try-On ───────────────────────────────────────────────────────────

async def generate_tryon_image(
    user_photo_path: str,
    outfit: Outfit,
    replicate_token: str,
) -> Optional[bytes]:
    """
    Generate a virtual try-on image using Replicate IDM-VTON.

    Applies garments sequentially:
      1. Top on the user photo
      2. Bottom on the result of step 1

    Returns JPEG bytes or None on failure.
    """
    try:
        import replicate as _replicate
    except ImportError:
        logger.error("replicate package not installed — run: pip install replicate")
        return None

    client = _replicate.Client(api_token=replicate_token)

    ref_path = Path(user_photo_path)
    if not ref_path.exists():
        logger.warning(f"Reference photo not found: {user_photo_path}")
        return None

    # Build ordered list of (image_path, category, description)
    garments: list[tuple[str, str, str]] = []
    if outfit.top and outfit.top.image_path and Path(outfit.top.image_path).exists():
        garments.append((outfit.top.image_path, "upper_body", outfit.top.display_name))
    if outfit.bottom and outfit.bottom.image_path and Path(outfit.bottom.image_path).exists():
        garments.append((outfit.bottom.image_path, "lower_body", outfit.bottom.display_name))

    if not garments:
        logger.warning("No garment images available for try-on")
        return None

    # Start with the user's reference photo
    current_image_bytes = ref_path.read_bytes()

    for garment_path, category, description in garments:
        try:
            garment_bytes = Path(garment_path).read_bytes()

            output = await client.async_run(
                _TRYON_MODEL,
                input={
                    "crop": False,
                    "seed": 42,
                    "steps": 30,
                    "category": category,
                    "force_dc": False,
                    "human_img": io.BytesIO(current_image_bytes),
                    "garm_img": io.BytesIO(garment_bytes),
                    "garment_des": description,
                    "mask_only": False,
                },
            )

            # output is a FileOutput or list — extract URL then download
            file_output = output[0] if isinstance(output, list) else output
            result_url = str(file_output)

            async with httpx.AsyncClient(timeout=60.0) as http:
                r = await http.get(result_url)
                r.raise_for_status()
                current_image_bytes = r.content

            logger.info(f"Try-on applied: {category} ({description})")

        except Exception as e:
            logger.error(f"Try-on failed for {category}: {e}", exc_info=True)
            # If the first garment fails, bail; if second fails, return what we have
            if category == "upper_body":
                return None
            break

    return current_image_bytes


# ─── Flat-lay Collage (fallback) ──────────────────────────────────────────────

def _load_item_image(path: str, size: tuple[int, int] = (300, 300)) -> Optional[Image.Image]:
    p = Path(path)
    if not p.exists():
        return None
    try:
        img = Image.open(p).convert("RGBA")
        img.thumbnail(size, Image.LANCZOS)
        canvas = Image.new("RGBA", size, (255, 255, 255, 0))
        x = (size[0] - img.width) // 2
        y = (size[1] - img.height) // 2
        canvas.paste(img, (x, y), img if img.mode == "RGBA" else None)
        return canvas
    except Exception:
        return None


def _placeholder(label: str, size: tuple[int, int] = (300, 300)) -> Image.Image:
    img = Image.new("RGB", size, (230, 230, 230))
    ImageDraw.Draw(img).text(
        (size[0] // 2, size[1] // 2), label, fill=(100, 100, 100), anchor="mm"
    )
    return img


async def generate_outfit_collage(outfit: Outfit) -> Optional[bytes]:
    """Flat-lay collage of clothing items — always available, no token needed."""
    item_size = (280, 280)
    padding = 20
    label_h = 30

    items = []
    for item in outfit.items:
        img = _load_item_image(item.image_path, item_size) if item.image_path else None
        if img is None:
            img = _placeholder(item.subcategory, item_size)
        items.append((item.display_name, img.convert("RGB")))

    if not items:
        return None

    cols = min(len(items), 3)
    rows = (len(items) + cols - 1) // cols
    total_w = cols * (item_size[0] + padding) + padding
    total_h = rows * (item_size[1] + label_h + padding) + padding

    canvas = Image.new("RGB", (total_w, total_h), (248, 248, 248))
    draw = ImageDraw.Draw(canvas)

    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 16)
        font_sm = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 13)
    except Exception:
        font = font_sm = ImageFont.load_default()

    for idx, (label, img) in enumerate(items):
        col, row = idx % cols, idx // cols
        x = padding + col * (item_size[0] + padding)
        y = padding + row * (item_size[1] + label_h + padding)
        draw.rectangle(
            [x - 5, y - 5, x + item_size[0] + 5, y + item_size[1] + label_h + 5],
            fill="white", outline=(220, 220, 220), width=1,
        )
        canvas.paste(img, (x, y))
        draw.text(
            (x + item_size[0] // 2, y + item_size[1] + label_h // 2),
            label[:30], fill=(60, 60, 60), font=font, anchor="mm",
        )

    if outfit.reasoning:
        footer = outfit.reasoning[:120] + ("…" if len(outfit.reasoning) > 120 else "")
        draw.text((total_w // 2, total_h - 18), footer, fill=(100, 100, 100), font=font_sm, anchor="mm")

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=90, optimize=True)
    return buf.getvalue()
