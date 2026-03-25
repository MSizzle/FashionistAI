import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Tokens & keys
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "")
# Weather via Open-Meteo — no API key needed

# Paths
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
IMAGES_DIR = DATA_DIR / "images"
DB_PATH = DATA_DIR / "fashionista.db"

# Ensure directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

# Claude model
CLAUDE_MODEL = "claude-opus-4-6"

# Weather defaults
DEFAULT_JACKET_THRESHOLD_F = 59.0   # feels-like °F below which jacket is suggested (≈15°C)
DEFAULT_UMBRELLA_RAIN_PROB = 0.4    # 0–1 probability threshold for umbrella
DEFAULT_WIND_JACKET_MPH = 15.0      # wind speed (mph) that triggers jacket

# Scoring weights (must sum to 1.0)
WEIGHT_STYLE = 0.40
WEIGHT_WEATHER = 0.35
WEIGHT_PALETTE = 0.15
WEIGHT_ROTATION = 0.10

# Outfit generation limits
MAX_CANDIDATE_TOPS = 15
MAX_CANDIDATE_BOTTOMS = 15
MAX_CANDIDATES_FOR_AI_RANKING = 20
