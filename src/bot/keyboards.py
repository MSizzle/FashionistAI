"""
Telegram inline and reply keyboard layouts.
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            ["👗 Get Outfit", "👔 My Wardrobe"],
            ["➕ Add Clothing", "⚙️ My Profile"],
            ["🎨 Style Refs", "📜 History"],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


def outfit_output_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("1 Best Outfit", callback_data="pref_single"),
            InlineKeyboardButton("Top 3 Outfits", callback_data="pref_triple"),
        ]
    ])


def style_modes_keyboard(selected: list[str] = None) -> InlineKeyboardMarkup:
    selected = selected or []
    modes = [
        "classic", "minimal", "preppy", "smart casual",
        "streetwear", "relaxed", "elevated casual", "business casual",
    ]
    buttons = []
    row = []
    for mode in modes:
        check = "✅ " if mode in selected else ""
        row.append(InlineKeyboardButton(f"{check}{mode}", callback_data=f"style_{mode}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("✓ Done", callback_data="style_done")])
    return InlineKeyboardMarkup(buttons)


def adventure_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛡️ Safe", callback_data="adv_safe")],
        [InlineKeyboardButton("⚖️ Balanced", callback_data="adv_balanced")],
        [InlineKeyboardButton("🎲 Adventurous", callback_data="adv_adventurous")],
    ])


def wardrobe_category_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("👕 Tops", callback_data="cat_tops"),
            InlineKeyboardButton("👖 Bottoms", callback_data="cat_bottoms"),
        ],
        [
            InlineKeyboardButton("🧥 Outerwear", callback_data="cat_outerwear"),
            InlineKeyboardButton("👟 Shoes", callback_data="cat_shoes"),
        ],
        [InlineKeyboardButton("💍 Accessories", callback_data="cat_accessories")],
        [InlineKeyboardButton("📋 All items", callback_data="cat_all")],
    ])


def confirm_outfit_keyboard(outfit_id: str = "", has_reference_photo: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("✅ Wearing this!", callback_data=f"worn_{outfit_id}"),
            InlineKeyboardButton("🔄 Try another", callback_data="regen_outfit"),
        ],
    ]
    if has_reference_photo:
        rows.append([InlineKeyboardButton("👤 Try it on me", callback_data=f"tryon_{outfit_id}")])
    rows.append([InlineKeyboardButton("🖼️ Flat-lay collage", callback_data=f"collage_{outfit_id}")])
    return InlineKeyboardMarkup(rows)


def rating_keyboard(outfit_id: str = "") -> InlineKeyboardMarkup:
    stars = ["⭐", "⭐⭐", "⭐⭐⭐", "⭐⭐⭐⭐", "⭐⭐⭐⭐⭐"]
    buttons = [[InlineKeyboardButton(s, callback_data=f"rate_{i+1}_{outfit_id}")] for i, s in enumerate(stars)]
    return InlineKeyboardMarkup(buttons)


def style_ref_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎨 General style inspo", callback_data="ref_style")],
        [InlineKeyboardButton("🧥 Outerwear preference", callback_data="ref_outerwear")],
        [InlineKeyboardButton("☂️ Umbrella preference", callback_data="ref_umbrella")],
        [InlineKeyboardButton("👔 Outfit example", callback_data="ref_outfit")],
    ])


def yes_no_keyboard(yes_data: str, no_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Yes", callback_data=yes_data),
            InlineKeyboardButton("No", callback_data=no_data),
        ]
    ])


def skip_keyboard(callback_data: str = "skip") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("Skip →", callback_data=callback_data)]])


def location_request_keyboard() -> ReplyKeyboardMarkup:
    """Shows a GPS share button plus a manual entry option."""
    return ReplyKeyboardMarkup(
        [[KeyboardButton("📍 Share my location", request_location=True)],
         [KeyboardButton("✏️ Type city manually")]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
