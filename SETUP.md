# Fashionista — Setup Guide

## 1. Get your API keys

| Key | Where to get it |
|-----|----------------|
| `TELEGRAM_BOT_TOKEN` | Message @BotFather on Telegram → `/newbot` |
| `ANTHROPIC_API_KEY` | console.anthropic.com |
| `REPLICATE_API_TOKEN` | replicate.com/account/api-tokens (optional — for virtual try-on) |

## 2. Install dependencies

```bash
cd fashionista
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Configure environment

```bash
cp .env.example .env
# Edit .env and fill in your three API keys
```

## 4. Run

```bash
python main.py
```

## 5. First use in Telegram

1. `/start` — the bot will walk you through setup
2. Tell it your city, colour palette, and style preferences
3. Use `/add` to upload clothing photos one at a time
4. Once you have at least 1 top and 1 bottom: `/outfit`

---

## Command Reference

| Command | Description |
|---------|-------------|
| `/outfit` | Get today's outfit recommendation |
| `/add` | Add a clothing item (send a photo) |
| `/wardrobe` | Browse your wardrobe |
| `/profile` | View / edit style profile |
| `/setup` | Re-run the setup wizard |
| `/refs` | Add style reference images |
| `/history` | View recent outfits |
| `/help` | Show all commands |
