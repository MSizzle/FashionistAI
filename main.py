"""
Fashionista — Telegram Personal Stylist Bot
Entry point.
"""
import asyncio
import logging

from config import TELEGRAM_BOT_TOKEN, ANTHROPIC_API_KEY
from src.wardrobe.database import init_db
from src.bot.handlers import build_app

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def _check_config():
    missing = []
    if not TELEGRAM_BOT_TOKEN:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not ANTHROPIC_API_KEY:
        missing.append("ANTHROPIC_API_KEY")
    if missing:
        raise EnvironmentError(
            f"Missing required environment variables: {', '.join(missing)}\n"
            "Copy .env.example to .env and fill in your keys."
        )


def main():
    _check_config()

    # Init DB before starting the bot (uses a temporary event loop, then exits cleanly)
    logger.info("Initialising database...")
    asyncio.run(init_db())
    logger.info("Database ready.")

    # run_polling() is synchronous in PTB v20+ — it manages its own event loop.
    # Do NOT call it inside asyncio.run(); that causes the "Cannot close a running
    # event loop" conflict.
    app = build_app()
    logger.info("Starting Fashionista bot — press Ctrl+C to stop.")
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
