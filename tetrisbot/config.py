"""Settings for the bot: file locations, channels, roles and secrets.

Importing this module has no side effects. Secrets are only read from `.env`
when `load_secrets()` is called.
"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_DIR / "assets"

# Every cat each user gets from /catfact is saved here
INVENTORY_DB_PATH = PROJECT_DIR / "cat_data" / "cats.db"

# The cats sold in /catshop
SHOP_CATS_PATH = PROJECT_DIR / "tetrisbot" / "cats" / "shop_cats.json"

CAT_API_URL = "https://api.thecatapi.com/v1"

# Text channels where the cat commands work
BOT_CHANNELS: frozenset[str] = frozenset({"cat-fact", "bot-test"})
STATS_CHANNEL = "bot-test"
TIP_CHANNEL = "cat-fact"  # after an update that changes a command, players are told here to refresh Discord
# The bot posts its log here (make it visible to mods only)
LOG_CHANNEL = "bot-logs"
# Pinged in #bot-logs when something is logged at ERROR or above
LOG_PING_ROLE_ID = 1581891372485709824  # Developer

TGOD_DISCORD_USER_ID = 382422166773170177
# The bot's own account. It has every cat, so it's left off /catleaderboard
TETRISBOT_USER_ID = 1581384111573176332

# Roles that can use /givecat, /givecatpoints, /undosale and /undopurchase, and see someone else's /catpoints
# (server admins can too)
GIVE_CAT_ROLES: dict[str, int] = {
    "Pingus": 1431048296516030616,
    "Pingus HR": 1433233614887456899,
    "HR Department": 1430580812583276594,
    "Developer": 1581891372485709824,
}
GIVE_CAT_ROLE_IDS: frozenset[int] = frozenset(GIVE_CAT_ROLES.values())

# Members with any of these roles are never pinged by /ily or /undress
NO_PING_ROLES: dict[str, int] = {
    "Pingus": 1431048296516030616,
    "Pingus HR": 1433233614887456899,
    "HR Department": 1430580812583276594,
    "Trusted Adult": 1529539602703056906,
    "Developer": 1581891372485709824,
}
NO_PING_ROLE_IDS: frozenset[int] = frozenset(NO_PING_ROLES.values())


@dataclass(frozen=True)
class Secrets:
    """API credentials, read from `.env` or the environment."""
    discord_token: str
    cat_api_key: str


def load_secrets() -> Secrets:
    """Read the bot's secrets from the project's `.env` file (or the environment)."""
    load_dotenv(PROJECT_DIR / ".env")
    return Secrets(discord_token=os.environ["DISCORD_BOT_TOKEN"],
                   cat_api_key=os.environ["CAT_API_KEY"])
