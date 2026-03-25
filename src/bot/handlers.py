"""
Telegram bot handlers.

Command map:
  /start    — welcome + onboarding
  /setup    — re-run setup wizard
  /add      — add a wardrobe item (photo)
  /outfit   — get today's outfit recommendation
  /wardrobe — browse wardrobe
  /profile  — view / edit style profile
  /refs     — manage style reference images
  /history  — view recent outfit history
  /help     — command list
"""
import io
import logging

from telegram import Update, Message
from telegram.constants import ParseMode, ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from config import TELEGRAM_BOT_TOKEN
from src.bot import states
from src.bot.keyboards import (
    main_menu_keyboard, outfit_output_keyboard, style_modes_keyboard,
    adventure_keyboard, wardrobe_category_keyboard, confirm_outfit_keyboard,
    style_ref_type_keyboard, skip_keyboard, location_request_keyboard,
)
from src.wardrobe.database import (
    init_db, save_wardrobe_item, get_wardrobe_items, get_wardrobe_count,
    get_state, set_state, save_style_reference, get_style_references,
    save_outfit_history, get_recent_outfits, update_item_worn, get_wardrobe_item,
)
from src.wardrobe.ingestion import ingest_clothing_item
from src.profile.manager import (
    get_profile, set_location, set_color_palette, set_style_modes,
    set_output_preference, set_adventure_level, format_profile_summary,
    set_reference_photo,
)
from src.weather.service import geocode_location, reverse_geocode
from src.recommendation.engine import recommend
from src.image_gen.generator import generate_outfit_collage, generate_tryon_image
from src.wardrobe.models import Outfit

logger = logging.getLogger(__name__)


# ─── Helpers ──────────────────────────────────────────────────────────────────

async def _reply(update: Update, text: str, **kwargs) -> Message:
    return await update.effective_message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, **kwargs
    )


async def _typing(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action=ChatAction.TYPING
    )


def _add_more_prompt() -> str:
    return "\n\n📸 Send another photo to keep building your wardrobe, or tap *👗 Get Outfit* when you're ready."


# ─── /start ───────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    profile = await get_profile(user.id)
    await set_state(user.id, states.IDLE)

    if not profile.get("location"):
        await update.message.reply_text(
            f"👋 Hey {user.first_name}! I'm *Fashionista* — your personal AI stylist.\n\n"
            "I'll recommend outfits from your wardrobe based on the weather and your style.\n\n"
            "Let's set up your profile first.\n\n"
            "📍 *Step 1 of 5 — Location*\n\nTap the button below to share your location automatically, "
            "or tap *✏️ Type city manually* if you prefer.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=location_request_keyboard(),
        )
        await set_state(user.id, states.ONBOARD_LOCATION)
    else:
        counts = await get_wardrobe_count(user.id)
        total = sum(counts.values())
        if total == 0:
            await update.message.reply_text(
                f"Welcome back, {user.first_name}! 👋\n\n"
                "Your wardrobe is still empty — let's fix that!\n\n"
                "📸 Send me a photo of a clothing item to add it.",
                reply_markup=main_menu_keyboard(),
                parse_mode=ParseMode.MARKDOWN,
            )
            await set_state(user.id, states.ADDING_ITEM)
        else:
            await update.message.reply_text(
                f"Welcome back, {user.first_name}! 👋\n\n"
                f"You have *{total} items* in your wardrobe.\n"
                "Tap *👗 Get Outfit* for today's recommendation.",
                reply_markup=main_menu_keyboard(),
                parse_mode=ParseMode.MARKDOWN,
            )


# ─── /help ────────────────────────────────────────────────────────────────────

async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _reply(
        update,
        "*Fashionista — Commands*\n\n"
        "/outfit — Today's outfit recommendation\n"
        "/add — Add a clothing item (send a photo)\n"
        "/wardrobe — Browse your wardrobe\n"
        "/profile — View / edit your style profile\n"
        "/setup — Re-run the setup wizard\n"
        "/refs — Add style reference images\n"
        "/history — View recent outfits\n"
        "/help — This message",
        reply_markup=main_menu_keyboard(),
    )


# ─── /setup ───────────────────────────────────────────────────────────────────

async def cmd_setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_state(update.effective_user.id, states.ONBOARD_LOCATION)
    await update.message.reply_text(
        "📍 *Setup Step 1 of 5 — Location*\n\n"
        "Tap the button to share your location, or type a city name.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=location_request_keyboard(),
    )


# ─── /add ─────────────────────────────────────────────────────────────────────

async def cmd_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_state(update.effective_user.id, states.ADDING_ITEM)
    await _reply(
        update,
        "📸 *Add Clothing to Your Wardrobe*\n\n"
        "Send one photo, or *select multiple photos at once* to upload a whole batch — "
        "I'll analyse each item automatically.\n\n"
        "*Tips for best results:*\n"
        "• Lay items flat or hang them up\n"
        "• Good lighting, plain-ish background\n"
        "• One item per photo",
    )


# ─── /outfit ──────────────────────────────────────────────────────────────────

async def cmd_outfit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    await _typing(update, context)

    try:
        profile = await get_profile(user_id)
        n = 3 if profile.get("output_preference") == "triple" else 1

        counts = await get_wardrobe_count(user_id)
        if not counts.get("tops") and not counts.get("bottoms"):
            await _reply(
                update,
                "👗 Your wardrobe needs at least *one top* and *one bottom* before I can suggest outfits.\n\n"
                "📸 Send me a photo of a clothing item to get started.",
            )
            await set_state(user_id, states.ADDING_ITEM)
            return
        if not counts.get("tops"):
            await _reply(update, "👕 Please add at least one *top* to your wardrobe first. Send a photo!")
            await set_state(user_id, states.ADDING_ITEM)
            return
        if not counts.get("bottoms"):
            await _reply(update, "👖 Please add at least one *bottom* (trousers, jeans, shorts) first. Send a photo!")
            await set_state(user_id, states.ADDING_ITEM)
            return

        if not profile.get("location"):
            await _reply(
                update,
                "📍 I need your location to check the weather.\n\nWhat city are you in?",
            )
            await set_state(user_id, states.ONBOARD_LOCATION)
            return

        await _reply(update, "🌤️ Checking the weather and your wardrobe...")
        await _typing(update, context)

        outfits, weather = await recommend(user_id, n)

        if not outfits:
            await _reply(update, "😕 Couldn't find suitable outfits for today's weather. Try adding more items.")
            return

        await _reply(update, f"*Today's Weather*\n{weather.format_summary()}")

        has_ref = bool(profile.get("reference_photo_path"))

        for i, outfit in enumerate(outfits):
            outfit_key = f"outfit_{i}"
            context.user_data[outfit_key] = {
                "top_id": outfit.top.item_id,
                "bottom_id": outfit.bottom.item_id,
                "outerwear_id": outfit.outerwear.item_id if outfit.outerwear else None,
                "shoes_id": outfit.shoes.item_id if outfit.shoes else None,
            }
            await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
            await update.effective_message.reply_text(
                outfit.format_for_display(),
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=confirm_outfit_keyboard(outfit_key, has_reference_photo=has_ref),
            )

        if not has_ref:
            await _reply(
                update,
                "💡 _Tip: Use /myphoto to upload a photo of yourself — "
                "I can then show you actually wearing each outfit._",
            )

        await save_outfit_history(
            user_id,
            {"outfits": [o.top.item_id + "+" + o.bottom.item_id for o in outfits]},
            {"condition": weather.condition, "feels_like": weather.feels_like_f},
        )

    except ValueError as e:
        await _reply(update, f"⚠️ {e}")
    except Exception as e:
        logger.error(f"Outfit error: {e}", exc_info=True)
        await _reply(update, "Something went wrong. Please try again in a moment.")


# ─── /wardrobe ────────────────────────────────────────────────────────────────

async def cmd_wardrobe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    counts = await get_wardrobe_count(user_id)

    if not counts:
        await _reply(
            update,
            "Your wardrobe is empty! Send me a photo to add your first item. 📸",
            reply_markup=main_menu_keyboard(),
        )
        await set_state(user_id, states.ADDING_ITEM)
        return

    total = sum(counts.values())
    emoji = {"tops": "👕", "bottoms": "👖", "outerwear": "🧥", "shoes": "👟", "accessories": "💍"}
    lines = [f"*Your Wardrobe* ({total} items)\n"]
    for cat, count in sorted(counts.items()):
        lines.append(f"{emoji.get(cat, '•')} {cat.title()}: {count}")
    lines.append("\nWhich category would you like to see?")

    await _reply(update, "\n".join(lines), reply_markup=wardrobe_category_keyboard())


# ─── /profile ─────────────────────────────────────────────────────────────────

async def cmd_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    profile = await get_profile(update.effective_user.id)
    await _reply(update, format_profile_summary(profile), reply_markup=main_menu_keyboard())


# ─── /refs ────────────────────────────────────────────────────────────────────

async def cmd_refs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _reply(
        update,
        "🎨 *Style References*\n\nWhat kind of reference image would you like to add?",
        reply_markup=style_ref_type_keyboard(),
    )


# ─── /myphoto ─────────────────────────────────────────────────────────────────

async def cmd_myphoto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    profile = await get_profile(user_id)
    has_photo = bool(profile.get("reference_photo_path"))

    await set_state(user_id, states.ADDING_REFERENCE_PHOTO)
    await update.message.reply_text(
        ("📸 *Update your reference photo*\n\n" if has_photo else "📸 *Add your reference photo*\n\n")
        + "Send me a clear *full-body photo* of yourself.\n\n"
        "I'll use it to show you wearing each outfit recommendation.\n\n"
        "*Tips for best results:*\n"
        "• Stand straight, arms slightly away from body\n"
        "• Plain background, good lighting\n"
        "• Wear something fitted so the AI can see your silhouette\n"
        "• Front-facing",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_menu_keyboard(),
    )


# ─── /history ─────────────────────────────────────────────────────────────────

async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    history = await get_recent_outfits(update.effective_user.id, days=14)
    if not history:
        await _reply(update, "📜 No outfit history yet. Use /outfit to get your first recommendation!")
        return
    lines = ["*Recent Outfits*\n"]
    for h in history[:7]:
        rating = "⭐" * h["rating"] if h.get("rating") else ""
        lines.append(f"• {h['date']} {rating}")
    await _reply(update, "\n".join(lines))


# ─── Location handler ─────────────────────────────────────────────────────────

async def handle_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles Telegram GPS share messages."""
    user_id = update.effective_user.id
    loc = update.message.location
    current_state, _ = await get_state(user_id)

    if current_state not in (states.ONBOARD_LOCATION, states.EDIT_LOCATION):
        return

    await _typing(update, context)
    try:
        canonical = await reverse_geocode(loc.latitude, loc.longitude)
        await set_location(user_id, canonical, loc.latitude, loc.longitude)

        if current_state == states.ONBOARD_LOCATION:
            await set_state(user_id, states.ONBOARD_PALETTE)
            await update.message.reply_text(
                f"✅ Got it — *{canonical}*\n\n"
                "🎨 *Step 2 of 5 — Your Colour Palette*\n\n"
                "List the colours that look best on you, separated by commas.\n"
                "_e.g._ `navy, camel, forest green, white, burgundy`",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=skip_keyboard("skip_palette"),
            )
        else:
            await set_state(user_id, states.IDLE)
            await update.message.reply_text(
                f"✅ Location updated to *{canonical}*.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=main_menu_keyboard(),
            )
    except Exception as e:
        logger.error(f"Reverse geocode failed: {e}")
        await update.message.reply_text(
            "Couldn't determine your city from that location. Please type your city name instead.",
            reply_markup=main_menu_keyboard(),
        )


# ─── Bulk photo batch processor ───────────────────────────────────────────────

async def _process_media_group(bot, user_id: int, chat_id: int, group_id: str, user_data: dict):
    """Runs as a plain asyncio task — waits for the album to fully arrive, then processes."""
    import asyncio
    await asyncio.sleep(2.5)  # allow Telegram to deliver all photos in the album

    photos: list[bytes] = user_data.get("media_groups", {}).pop(group_id, [])
    user_data.get("mg_scheduled", set()).discard(group_id)
    if not photos:
        return

    profile = await get_profile(user_id)
    palette = profile.get("color_palette") or []
    n = len(photos)

    progress = await bot.send_message(chat_id, f"🔍 Analysing {n} item{'s' if n > 1 else ''}...")

    success, failed, names = 0, 0, []
    for i, img_bytes in enumerate(photos):
        try:
            await bot.send_chat_action(chat_id, ChatAction.TYPING)
            item = await ingest_clothing_item(
                user_id=user_id,
                image_bytes=img_bytes,
                filename=f"bulk_{user_id}_{i}.jpg",
                user_color_palette=palette,
            )
            await save_wardrobe_item(item)
            success += 1
            names.append(item.display_name)
            await progress.edit_text(f"🔍 Analysing {n} items... ({i + 1}/{n} done)")
        except Exception as e:
            failed += 1
            logger.error(f"Bulk ingestion error item {i}: {e}", exc_info=True)

    bullets = "\n".join(f"• {nm}" for nm in names)
    summary = f"✅ *{success} item{'s' if success != 1 else ''} added!*\n\n{bullets}"
    if failed:
        summary += f"\n\n⚠️ {failed} photo{'s' if failed != 1 else ''} couldn't be analysed — try sending those individually with better lighting."
    summary += "\n\nSend more photos any time, or tap *👗 Get Outfit* when ready!"
    await progress.edit_text(summary, parse_mode=ParseMode.MARKDOWN)
    await set_state(user_id, states.ADDING_ITEM)


# ─── Photo handler ────────────────────────────────────────────────────────────

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    current_state, ctx = await get_state(user_id)
    profile = await get_profile(user_id)

    photo = update.message.photo[-1]
    file = await context.bot.get_file(photo.file_id)
    img_bytes = bytes(await file.download_as_bytearray())

    # ── Album / media group: buffer then batch-process via asyncio task
    media_group_id = update.message.media_group_id
    if media_group_id and current_state in (states.ADDING_ITEM, states.IDLE):
        import asyncio
        context.user_data.setdefault("media_groups", {}).setdefault(media_group_id, []).append(img_bytes)

        scheduled = context.user_data.setdefault("mg_scheduled", set())
        if media_group_id not in scheduled:
            scheduled.add(media_group_id)
            await set_state(user_id, states.ADDING_ITEM)
            await update.message.reply_text("📦 Album received — analysing each item automatically...")
            asyncio.create_task(
                _process_media_group(
                    context.bot, user_id, update.effective_chat.id,
                    media_group_id, context.user_data,
                )
            )
        return

    # ── Reference photo for virtual try-on
    if current_state == states.ADDING_REFERENCE_PHOTO:
        from config import IMAGES_DIR
        ref_path = IMAGES_DIR / f"ref_me_{user_id}.jpg"
        with open(ref_path, "wb") as f:
            f.write(img_bytes)
        await set_reference_photo(user_id, str(ref_path))
        await set_state(user_id, states.IDLE)
        await update.message.reply_text(
            "✅ *Reference photo saved!*\n\n"
            "Now when you get an outfit recommendation, tap *👤 Try it on me* "
            "to see yourself wearing it.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_menu_keyboard(),
        )
        return

    # ── Wardrobe item upload
    if current_state in (states.ADDING_ITEM, states.IDLE):
        await update.message.reply_text("🔍 Analysing your item — one moment...")
        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)

        try:
            palette = profile.get("color_palette") or []
            item = await ingest_clothing_item(
                user_id=user_id,
                image_bytes=img_bytes,
                filename=f"{photo.file_id}.jpg",
                user_color_palette=palette,
            )
            context.user_data["pending_item"] = item
            await set_state(user_id, states.ADDING_ITEM_NICKNAME)

            palette_note = "✅ Works with your palette" if item.palette_compatible else "⚠️ May not be in your palette"
            warmth_bar = "🌡️" * item.warmth_score + "○" * (5 - item.warmth_score)
            formal_bar = "⭐" * item.formality_score + "○" * (5 - item.formality_score)

            caption = (
                f"*Item detected!*\n\n"
                f"🏷️ *{item.nickname or item.display_name}*\n"
                f"📂 {item.category.title()} › {item.subcategory}\n"
                f"🎨 {item.primary_color}"
                + (f" / {item.secondary_color}" if item.secondary_color else "")
                + f"  •  {item.pattern}\n"
                f"🧵 {item.material}\n"
                f"🌡️ Warmth: {warmth_bar}\n"
                f"👔 Formality: {formal_bar}\n"
                f"🏷️ {', '.join(item.style_tags) if item.style_tags else '—'}\n"
                f"🎨 {palette_note}\n"
            )
            if item.standout_details:
                caption += f"✨ _{item.standout_details}_\n"

            caption += (
                f"\nSuggested name: *{item.nickname or item.display_name}*\n\n"
                "Type a different name to rename it, or press *Skip* to keep this name."
            )
            await update.message.reply_text(
                caption,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=skip_keyboard("skip_nickname"),
            )

        except Exception as e:
            logger.error(f"Ingestion error: {e}", exc_info=True)
            await update.message.reply_text(
                "❌ Couldn't analyse that photo. Try a clearer image — good lighting, "
                "single item, plain background helps a lot."
            )
            await set_state(user_id, states.ADDING_ITEM)

    # ── Style reference upload
    elif current_state in (states.ADDING_STYLE_REF, states.ADDING_JACKET_REF, states.ADDING_UMBRELLA_REF):
        ref_type = {
            states.ADDING_STYLE_REF: "style",
            states.ADDING_JACKET_REF: "outerwear",
            states.ADDING_UMBRELLA_REF: "umbrella",
        }[current_state]

        from config import IMAGES_DIR
        import uuid
        ref_path = IMAGES_DIR / f"ref_{user_id}_{uuid.uuid4()}.jpg"
        with open(ref_path, "wb") as f:
            f.write(img_bytes)

        await save_style_reference(user_id, str(ref_path), ref_type)
        await set_state(user_id, states.IDLE)
        await update.message.reply_text(
            f"✅ *{ref_type.title()} reference saved!*\n"
            "I'll use this when choosing outfits for you.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_menu_keyboard(),
        )

    else:
        await update.message.reply_text(
            "Got your photo! To add it as a wardrobe item, tap *➕ Add Clothing* first.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_menu_keyboard(),
        )


# ─── Text message handler ─────────────────────────────────────────────────────

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text.strip()

    menu_map = {
        "👗 Get Outfit": cmd_outfit,
        "👔 My Wardrobe": cmd_wardrobe,
        "➕ Add Clothing": cmd_add,
        "⚙️ My Profile": cmd_profile,
        "🎨 Style Refs": cmd_refs,
        "📜 History": cmd_history,
    }
    if text in menu_map:
        await menu_map[text](update, context)
        return

    current_state, ctx = await get_state(user_id)

    # ── Manual location entry prompt
    if text == "✏️ Type city manually":
        await update.message.reply_text(
            "✏️ Type your city name:",
            reply_markup=main_menu_keyboard(),
        )
        return

    # ── Location
    if current_state in (states.ONBOARD_LOCATION, states.EDIT_LOCATION):
        await _typing(update, context)
        try:
            lat, lon, canonical = await geocode_location(text)
            await set_location(user_id, canonical, lat, lon)

            if current_state == states.ONBOARD_LOCATION:
                await set_state(user_id, states.ONBOARD_PALETTE)
                await update.message.reply_text(
                    f"✅ Location set to *{canonical}*\n\n"
                    "🎨 *Step 2 of 5 — Your Colour Palette*\n\n"
                    "List the colours that look best on you, separated by commas.\n"
                    "_e.g._ `navy, camel, forest green, white, burgundy`\n\n"
                    "I'll use these to choose flattering outfits.",
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=skip_keyboard("skip_palette"),
                )
            else:
                await set_state(user_id, states.IDLE)
                await update.message.reply_text(
                    f"✅ Location updated to *{canonical}*.",
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=main_menu_keyboard(),
                )
        except Exception:
            await update.message.reply_text(
                "❌ Couldn't find that location. Try being more specific, e.g. `Paris, France`"
            )

    # ── Colour palette
    elif current_state in (states.ONBOARD_PALETTE, states.EDIT_PALETTE):
        colors = [c.strip().lower() for c in text.split(",") if c.strip()]
        await set_color_palette(user_id, colors)

        if current_state == states.ONBOARD_PALETTE:
            await set_state(user_id, states.ONBOARD_AVOID)
            await update.message.reply_text(
                f"✅ Saved: {', '.join(colors)}\n\n"
                "🚫 *Step 3 of 5 — Colours to Avoid*\n\n"
                "Any colours you want me to steer clear of? Or press Skip.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=skip_keyboard("skip_avoid"),
            )
        else:
            await set_state(user_id, states.IDLE)
            await update.message.reply_text("✅ Colour palette updated.", reply_markup=main_menu_keyboard())

    # ── Colours to avoid
    elif current_state in (states.ONBOARD_AVOID, states.EDIT_AVOID):
        avoid = [c.strip().lower() for c in text.split(",") if c.strip()]
        profile = await get_profile(user_id)
        await set_color_palette(user_id, profile.get("color_palette", []), avoid)

        if current_state == states.ONBOARD_AVOID:
            await set_state(user_id, states.ONBOARD_STYLE)
            await update.message.reply_text(
                f"✅ Noted — I'll avoid {', '.join(avoid)}.\n\n"
                "👔 *Step 4 of 5 — Your Style*\n\nTap all styles that feel like you:",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=style_modes_keyboard(),
            )
        else:
            await set_state(user_id, states.IDLE)
            await update.message.reply_text("✅ Updated.", reply_markup=main_menu_keyboard())

    # ── Item nickname
    elif current_state == states.ADDING_ITEM_NICKNAME:
        pending = context.user_data.get("pending_item")
        if pending:
            pending.nickname = text
            await save_wardrobe_item(pending)
            context.user_data.pop("pending_item", None)
        await set_state(user_id, states.ADDING_ITEM)
        await update.message.reply_text(
            f"✅ *{text}* added to your wardrobe!" + _add_more_prompt(),
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_menu_keyboard(),
        )

    else:
        await update.message.reply_text(
            "Use the menu below, or tap *👗 Get Outfit* for today's recommendation.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=main_menu_keyboard(),
        )


# ─── Callback query handler ───────────────────────────────────────────────────

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    data = query.data

    # ── Output preference (handles both onboarding and settings change)
    if data in ("pref_single", "pref_triple"):
        pref = "single" if data == "pref_single" else "triple"
        await set_output_preference(user_id, pref)
        label = "1 best outfit" if pref == "single" else "top 3 outfits"

        current_state, _ = await get_state(user_id)
        if current_state == states.ONBOARD_PREFERENCE:
            # Setup complete — now ask them to build their wardrobe
            await set_state(user_id, states.ADDING_ITEM)
            await query.edit_message_text(
                f"✅ Got it — I'll recommend {label}.\n\n"
                "🎉 *Setup complete!*\n\n"
                "Now let's build your wardrobe.\n\n"
                "📸 Send one photo, or *select multiple photos at once* to add a whole batch.\n"
                "Lay items flat, good lighting — I'll analyse each one automatically.",
                parse_mode=ParseMode.MARKDOWN,
            )
        else:
            await query.edit_message_text(
                f"✅ I'll now show you {label} per recommendation.",
                reply_markup=main_menu_keyboard(),
            )

    # ── Style mode selection (toggle)
    elif data.startswith("style_") and data != "style_done":
        mode = data[6:]
        profile = await get_profile(user_id)
        selected = list(profile.get("style_modes") or [])
        if mode in selected:
            selected.remove(mode)
        else:
            selected.append(mode)
        await set_style_modes(user_id, selected)
        await query.edit_message_reply_markup(style_modes_keyboard(selected))

    elif data == "style_done":
        profile = await get_profile(user_id)
        current_state, _ = await get_state(user_id)
        modes = profile.get("style_modes") or []

        if not modes:
            # Nothing selected — pick a default
            await set_style_modes(user_id, ["smart casual"])
            modes = ["smart casual"]

        if current_state == states.ONBOARD_STYLE:
            await set_state(user_id, states.ONBOARD_PREFERENCE)
            await query.edit_message_text(
                f"✅ Style set: {', '.join(modes)}\n\n"
                "👗 *Step 5 of 5 — Outfit Recommendations*\n\n"
                "How many outfits would you like me to suggest each time?",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=outfit_output_keyboard(),
            )
        else:
            await set_state(user_id, states.IDLE)
            await query.edit_message_text(
                f"✅ Style updated: {', '.join(modes)}",
                reply_markup=main_menu_keyboard(),
            )

    # ── Skip onboarding steps
    elif data == "skip_palette":
        current_state, _ = await get_state(user_id)
        if current_state == states.ONBOARD_PALETTE:
            await set_state(user_id, states.ONBOARD_AVOID)
            await query.edit_message_text(
                "🚫 *Step 3 of 5 — Colours to Avoid*\n\n"
                "Any colours to steer clear of? Or press Skip.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=skip_keyboard("skip_avoid"),
            )

    elif data == "skip_avoid":
        current_state, _ = await get_state(user_id)
        if current_state == states.ONBOARD_AVOID:
            await set_state(user_id, states.ONBOARD_STYLE)
            await query.edit_message_text(
                "👔 *Step 4 of 5 — Your Style*\n\nTap all styles that feel like you:",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=style_modes_keyboard(),
            )

    elif data == "skip_nickname":
        pending = context.user_data.get("pending_item")
        if pending:
            await save_wardrobe_item(pending)
            saved_name = pending.nickname or pending.display_name
            context.user_data.pop("pending_item", None)
        else:
            saved_name = "item"
        await set_state(user_id, states.ADDING_ITEM)
        await query.edit_message_text(
            f"✅ *{saved_name}* added to your wardrobe!" + _add_more_prompt(),
            parse_mode=ParseMode.MARKDOWN,
        )

    # ── Adventure level
    elif data.startswith("adv_"):
        level = data[4:]
        await set_adventure_level(user_id, level)
        await query.edit_message_text(
            f"✅ Outfit style set to *{level}*.", parse_mode=ParseMode.MARKDOWN
        )

    # ── Wardrobe browse by category
    elif data.startswith("cat_"):
        cat = data[4:]
        items = await get_wardrobe_items(user_id) if cat == "all" else await get_wardrobe_items(user_id, cat)

        if not items:
            await query.edit_message_text(f"No {cat} in your wardrobe yet. Send a photo to add some!")
            return

        lines = [f"*{cat.title()} ({len(items)} items)*\n"]
        for item in items[:25]:
            last = f", last worn {item.last_worn}" if item.last_worn else ""
            stars = f" {'⭐'*item.user_rating}" if item.user_rating else ""
            lines.append(f"• {item.display_name}{stars}{last}")
        if len(items) > 25:
            lines.append(f"\n_...and {len(items)-25} more_")
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)

    # ── Style reference type selection
    elif data.startswith("ref_"):
        state_map = {
            "ref_style": states.ADDING_STYLE_REF,
            "ref_outerwear": states.ADDING_JACKET_REF,
            "ref_umbrella": states.ADDING_UMBRELLA_REF,
            "ref_outfit": states.ADDING_STYLE_REF,
        }
        await set_state(user_id, state_map.get(data, states.ADDING_STYLE_REF))
        await query.edit_message_text("📸 Send me the reference photo now.")

    # ── Mark outfit as worn
    elif data.startswith("worn_"):
        outfit_key = data[5:]
        outfit_data = context.user_data.get(outfit_key, {})
        for key in ("top_id", "bottom_id", "outerwear_id", "shoes_id"):
            item_id = outfit_data.get(key)
            if item_id:
                await update_item_worn(item_id)
        await query.edit_message_text("✅ Logged! Have a great day 🌟")

    # ── Regenerate
    elif data == "regen_outfit":
        await query.edit_message_text("🔄 Finding a different combination...")
        await cmd_outfit(update, context)

    # ── Virtual try-on
    elif data.startswith("tryon_"):
        from config import REPLICATE_API_TOKEN
        outfit_key = data[6:]
        outfit_data = context.user_data.get(outfit_key)
        if not outfit_data:
            await query.message.reply_text("Outfit data expired. Use /outfit again.")
            return

        profile = await get_profile(user_id)
        ref_path = profile.get("reference_photo_path")
        if not ref_path:
            await query.message.reply_text(
                "No reference photo found. Use /myphoto to upload one first."
            )
            return
        if not REPLICATE_API_TOKEN:
            await query.message.reply_text(
                "⚠️ REPLICATE_API_TOKEN not set. Add it to your .env file to enable try-on.\n"
                "Get a free token at replicate.com"
            )
            return

        await query.edit_message_reply_markup()  # remove buttons while processing
        msg = await query.message.reply_text("👗 Generating try-on image — this takes ~30 seconds...")
        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.UPLOAD_PHOTO)

        top = await get_wardrobe_item(outfit_data.get("top_id", ""))
        bottom = await get_wardrobe_item(outfit_data.get("bottom_id", ""))
        if not top or not bottom:
            await msg.edit_text("Couldn't load outfit item data.")
            return

        ow = await get_wardrobe_item(outfit_data["outerwear_id"]) if outfit_data.get("outerwear_id") else None
        outfit = Outfit(top=top, bottom=bottom, outerwear=ow)
        result = await generate_tryon_image(ref_path, outfit, REPLICATE_API_TOKEN)

        if result:
            await msg.delete()
            await context.bot.send_photo(
                chat_id=update.effective_chat.id,
                photo=io.BytesIO(result),
                caption=f"👤 You wearing: {top.display_name} + {bottom.display_name}",
            )
        else:
            await msg.edit_text(
                "❌ Try-on generation failed. Make sure your reference photo is a clear "
                "full-body shot, and your clothing photos are clean and well-lit."
            )

    # ── Outfit collage
    elif data.startswith("collage_"):
        outfit_key = data[8:]
        outfit_data = context.user_data.get(outfit_key)
        if not outfit_data:
            await query.message.reply_text("Outfit data expired. Use /outfit again.")
            return

        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.UPLOAD_PHOTO)
        top = await get_wardrobe_item(outfit_data.get("top_id", ""))
        bottom = await get_wardrobe_item(outfit_data.get("bottom_id", ""))
        if not top or not bottom:
            await query.message.reply_text("Couldn't load item images.")
            return

        ow = await get_wardrobe_item(outfit_data["outerwear_id"]) if outfit_data.get("outerwear_id") else None
        shoes = await get_wardrobe_item(outfit_data["shoes_id"]) if outfit_data.get("shoes_id") else None
        outfit = Outfit(top=top, bottom=bottom, outerwear=ow, shoes=shoes)
        collage = await generate_outfit_collage(outfit)
        if collage:
            await context.bot.send_photo(
                chat_id=update.effective_chat.id,
                photo=io.BytesIO(collage),
                caption="🖼️ Outfit flat-lay",
            )
        else:
            await query.message.reply_text("Couldn't generate collage — clothing photos may be missing.")

    # ── Rating
    elif data.startswith("rate_"):
        parts = data.split("_")
        if len(parts) >= 2:
            try:
                stars = int(parts[1])
                await query.edit_message_text(f"{'⭐' * stars} Thanks for the feedback!")
            except (ValueError, IndexError):
                pass


# ─── App builder ──────────────────────────────────────────────────────────────

def build_app() -> Application:
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("setup", cmd_setup))
    app.add_handler(CommandHandler("add", cmd_add))
    app.add_handler(CommandHandler("outfit", cmd_outfit))
    app.add_handler(CommandHandler("wardrobe", cmd_wardrobe))
    app.add_handler(CommandHandler("profile", cmd_profile))
    app.add_handler(CommandHandler("refs", cmd_refs))
    app.add_handler(CommandHandler("history", cmd_history))
    app.add_handler(CommandHandler("myphoto", cmd_myphoto))

    app.add_handler(MessageHandler(filters.LOCATION, handle_location))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(CallbackQueryHandler(handle_callback))

    return app
