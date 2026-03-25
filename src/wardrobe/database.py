"""
SQLite database layer for wardrobe items, user profiles, style references,
outfit history, and conversation state.
"""
import json
import uuid
import aiosqlite
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from config import DB_PATH
from src.wardrobe.models import WardrobeItem


SCHEMA = """
CREATE TABLE IF NOT EXISTS wardrobe_items (
    item_id         TEXT PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    image_path      TEXT NOT NULL,
    category        TEXT NOT NULL,
    subcategory     TEXT NOT NULL,
    primary_color   TEXT NOT NULL,
    secondary_color TEXT,
    pattern         TEXT DEFAULT 'solid',
    material        TEXT DEFAULT 'unknown',
    warmth_score    INTEGER NOT NULL DEFAULT 3,
    thickness       TEXT DEFAULT 'medium',
    formality_score INTEGER NOT NULL DEFAULT 2,
    fit_silhouette  TEXT DEFAULT 'regular',
    seasonality     TEXT DEFAULT 'all-season',
    style_tags      TEXT DEFAULT '[]',
    layering_compat TEXT DEFAULT 'yes',
    palette_compat  INTEGER DEFAULT 1,
    waterproof      INTEGER DEFAULT 0,
    standout_details TEXT DEFAULT '',
    user_rating     INTEGER,
    wear_count      INTEGER DEFAULT 0,
    last_worn       TEXT,
    nickname        TEXT,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id                   INTEGER PRIMARY KEY,
    location                  TEXT,
    latitude                  REAL,
    longitude                 REAL,
    color_palette             TEXT DEFAULT '[]',
    colors_to_avoid           TEXT DEFAULT '[]',
    style_modes               TEXT DEFAULT '["smart casual"]',
    fit_preferences           TEXT DEFAULT 'regular',
    adventure_level           TEXT DEFAULT 'balanced',
    outerwear_preferences     TEXT DEFAULT '',
    umbrella_preference       INTEGER DEFAULT 1,
    output_preference         TEXT DEFAULT 'single',
    jacket_threshold_f        REAL DEFAULT 59.0,
    umbrella_rain_prob        REAL DEFAULT 0.4,
    runs_warm                 INTEGER DEFAULT 0,
    created_at                TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at                TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS style_references (
    ref_id      TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    image_path  TEXT NOT NULL,
    ref_type    TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS outfit_history (
    history_id      TEXT PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    outfit_json     TEXT NOT NULL,
    worn_date       TEXT NOT NULL,
    weather_context TEXT DEFAULT '{}',
    user_rating     INTEGER,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversation_state (
    user_id     INTEGER PRIMARY KEY,
    state       TEXT DEFAULT 'idle',
    context     TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_wardrobe_user ON wardrobe_items(user_id);
CREATE INDEX IF NOT EXISTS idx_wardrobe_category ON wardrobe_items(user_id, category);
CREATE INDEX IF NOT EXISTS idx_outfit_history_user ON outfit_history(user_id, worn_date);
"""


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        await db.commit()


# ─── Wardrobe ──────────────────────────────────────────────────────────────

async def save_wardrobe_item(item: WardrobeItem) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT OR REPLACE INTO wardrobe_items
               (item_id, user_id, image_path, category, subcategory,
                primary_color, secondary_color, pattern, material,
                warmth_score, thickness, formality_score, fit_silhouette,
                seasonality, style_tags, layering_compat, palette_compat,
                waterproof, standout_details, user_rating, wear_count,
                last_worn, nickname)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                item.item_id, item.user_id, item.image_path,
                item.category, item.subcategory,
                item.primary_color, item.secondary_color,
                item.pattern, item.material,
                item.warmth_score, item.thickness,
                item.formality_score, item.fit_silhouette,
                item.seasonality, json.dumps(item.style_tags),
                item.layering_compatibility,
                int(item.palette_compatible), int(item.waterproof),
                item.standout_details, item.user_rating,
                item.wear_count,
                item.last_worn.isoformat() if item.last_worn else None,
                item.nickname,
            ),
        )
        await db.commit()


def _row_to_item(row) -> WardrobeItem:
    return WardrobeItem(
        item_id=row[0], user_id=row[1], image_path=row[2],
        category=row[3], subcategory=row[4],
        primary_color=row[5], secondary_color=row[6],
        pattern=row[7], material=row[8],
        warmth_score=row[9], thickness=row[10],
        formality_score=row[11], fit_silhouette=row[12],
        seasonality=row[13],
        style_tags=json.loads(row[14] or "[]"),
        layering_compatibility=row[15],
        palette_compatible=bool(row[16]),
        waterproof=bool(row[17]),
        standout_details=row[18] or "",
        user_rating=row[19],
        wear_count=row[20] or 0,
        last_worn=date.fromisoformat(row[21]) if row[21] else None,
        nickname=row[22],
    )


async def get_wardrobe_items(user_id: int, category: Optional[str] = None) -> list[WardrobeItem]:
    async with aiosqlite.connect(DB_PATH) as db:
        if category:
            cursor = await db.execute(
                "SELECT item_id,user_id,image_path,category,subcategory,"
                "primary_color,secondary_color,pattern,material,"
                "warmth_score,thickness,formality_score,fit_silhouette,"
                "seasonality,style_tags,layering_compat,palette_compat,"
                "waterproof,standout_details,user_rating,wear_count,last_worn,nickname "
                "FROM wardrobe_items WHERE user_id=? AND category=? ORDER BY wear_count ASC",
                (user_id, category),
            )
        else:
            cursor = await db.execute(
                "SELECT item_id,user_id,image_path,category,subcategory,"
                "primary_color,secondary_color,pattern,material,"
                "warmth_score,thickness,formality_score,fit_silhouette,"
                "seasonality,style_tags,layering_compat,palette_compat,"
                "waterproof,standout_details,user_rating,wear_count,last_worn,nickname "
                "FROM wardrobe_items WHERE user_id=? ORDER BY category, wear_count ASC",
                (user_id,),
            )
        rows = await cursor.fetchall()
    return [_row_to_item(r) for r in rows]


async def get_wardrobe_item(item_id: str) -> Optional[WardrobeItem]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT item_id,user_id,image_path,category,subcategory,"
            "primary_color,secondary_color,pattern,material,"
            "warmth_score,thickness,formality_score,fit_silhouette,"
            "seasonality,style_tags,layering_compat,palette_compat,"
            "waterproof,standout_details,user_rating,wear_count,last_worn,nickname "
            "FROM wardrobe_items WHERE item_id=?",
            (item_id,),
        )
        row = await cursor.fetchone()
    return _row_to_item(row) if row else None


async def delete_wardrobe_item(item_id: str, user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "DELETE FROM wardrobe_items WHERE item_id=? AND user_id=?",
            (item_id, user_id),
        )
        await db.commit()
        return cursor.rowcount > 0


async def update_item_worn(item_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE wardrobe_items SET wear_count=wear_count+1, last_worn=? WHERE item_id=?",
            (date.today().isoformat(), item_id),
        )
        await db.commit()


async def update_item_nickname(item_id: str, user_id: int, nickname: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE wardrobe_items SET nickname=? WHERE item_id=? AND user_id=?",
            (nickname, item_id, user_id),
        )
        await db.commit()


async def get_wardrobe_count(user_id: int) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT category, COUNT(*) FROM wardrobe_items WHERE user_id=? GROUP BY category",
            (user_id,),
        )
        rows = await cursor.fetchall()
    return {r[0]: r[1] for r in rows}


# ─── User Profile ──────────────────────────────────────────────────────────

async def get_or_create_profile(user_id: int) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
        )
        row = await cursor.fetchone()
        if not row:
            await db.execute(
                "INSERT INTO user_profiles (user_id) VALUES (?)", (user_id,)
            )
            await db.commit()
            cursor = await db.execute(
                "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
            )
            row = await cursor.fetchone()
        cols = [d[0] for d in cursor.description]
    profile = dict(zip(cols, row))
    # Deserialize JSON fields
    for field in ("color_palette", "colors_to_avoid", "style_modes"):
        if isinstance(profile.get(field), str):
            profile[field] = json.loads(profile[field])
    return profile


async def update_profile(user_id: int, updates: dict) -> None:
    # Serialize list fields
    for field in ("color_palette", "colors_to_avoid", "style_modes"):
        if field in updates and isinstance(updates[field], list):
            updates[field] = json.dumps(updates[field])
    updates["updated_at"] = datetime.now().isoformat()
    updates["user_id"] = user_id

    cols = [k for k in updates if k != "user_id"]
    set_clause = ", ".join(f"{c}=?" for c in cols)
    values = [updates[c] for c in cols] + [user_id]

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE user_profiles SET {set_clause} WHERE user_id=?", values
        )
        await db.commit()


# ─── Style References ──────────────────────────────────────────────────────

async def save_style_reference(user_id: int, image_path: str, ref_type: str, description: str = "") -> str:
    ref_id = str(uuid.uuid4())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO style_references (ref_id, user_id, image_path, ref_type, description) VALUES (?,?,?,?,?)",
            (ref_id, user_id, image_path, ref_type, description),
        )
        await db.commit()
    return ref_id


async def get_style_references(user_id: int, ref_type: Optional[str] = None) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        if ref_type:
            cursor = await db.execute(
                "SELECT ref_id, image_path, ref_type, description, created_at "
                "FROM style_references WHERE user_id=? AND ref_type=? ORDER BY created_at DESC",
                (user_id, ref_type),
            )
        else:
            cursor = await db.execute(
                "SELECT ref_id, image_path, ref_type, description, created_at "
                "FROM style_references WHERE user_id=? ORDER BY created_at DESC",
                (user_id,),
            )
        rows = await cursor.fetchall()
        cols = [d[0] for d in cursor.description]
    return [dict(zip(cols, r)) for r in rows]


# ─── Outfit History ────────────────────────────────────────────────────────

async def save_outfit_history(user_id: int, outfit_data: dict, weather_context: dict) -> str:
    history_id = str(uuid.uuid4())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO outfit_history (history_id, user_id, outfit_json, worn_date, weather_context) VALUES (?,?,?,?,?)",
            (history_id, user_id, json.dumps(outfit_data), date.today().isoformat(), json.dumps(weather_context)),
        )
        await db.commit()
    return history_id


async def get_recent_outfits(user_id: int, days: int = 7) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT outfit_json, worn_date, user_rating FROM outfit_history "
            "WHERE user_id=? AND worn_date >= date('now', ?) ORDER BY worn_date DESC",
            (user_id, f"-{days} days"),
        )
        rows = await cursor.fetchall()
    return [{"outfit": json.loads(r[0]), "date": r[1], "rating": r[2]} for r in rows]


# ─── Conversation State ────────────────────────────────────────────────────

async def get_state(user_id: int) -> tuple[str, dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT state, context FROM conversation_state WHERE user_id=?", (user_id,)
        )
        row = await cursor.fetchone()
    if not row:
        return "idle", {}
    return row[0], json.loads(row[1] or "{}")


async def set_state(user_id: int, state: str, context: dict = None) -> None:
    ctx = json.dumps(context or {})
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO conversation_state (user_id, state, context) VALUES (?,?,?)",
            (user_id, state, ctx),
        )
        await db.commit()
