"""One-off: give Christmas Pingus to everyone who used /catfact on Christmas Day 2026
(midnight Eastern on December 25 to midnight Pacific, 3 AM Eastern on December 26).

The bot gives it by itself while it's running the Christmas update. This catches up anyone who used
/catfact that day before the bot was restarted with it. They're found from the bot's replies in
#cat-fact and #bot-test. People who already have it are skipped, so running it twice is safe.

Run it on the bot server, from the project folder:
    uv run --only-group bot python -m scripts.give_christmas_cat            # dry run: only shows who would get it
    uv run --only-group bot python -m scripts.give_christmas_cat --write    # backs up cats.db, then gives it
"""
import argparse
import asyncio
import shutil
import sqlite3
from datetime import datetime, timezone

import discord

from scripts.give_beta_cat import give_special_cat, is_catfact_reply, users_from_discord
from tetrisbot.cats.christmas import CHRISTMAS_CAT, CHRISTMAS_END, CHRISTMAS_START, is_christmas
from tetrisbot.config import BOT_CHANNELS, load_secrets
from tetrisbot.config import INVENTORY_DB_PATH as DB_PATH


def is_christmas_use(message: discord.Message, bot_id: int) -> bool:
    """True if this is the bot's reply to a /catfact on Christmas, even if it couldn't fetch a cat."""
    if message.author.id != bot_id or message.interaction_metadata is None:
        return False
    failed = (message.content or "").startswith("Sorry, I wasn't able to fetch a cat")
    return is_christmas(message.created_at) and (failed or is_catfact_reply(message, bot_id))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="actually give the cat (default: dry run)")
    args = parser.parse_args()

    names = asyncio.run(users_from_discord(load_secrets().discord_token, BOT_CHANNELS, is_christmas_use,
                                           before=CHRISTMAS_END, after=CHRISTMAS_START))
    db = sqlite3.connect(DB_PATH)
    already = {user_id for (user_id,) in db.execute(
        "SELECT user_id FROM found_cats WHERE cat_name = ?", (CHRISTMAS_CAT["name"],))}
    to_give = set(names) - already

    print(f"\n{len(names)} people used /catfact on Christmas. "
          f"{len(names.keys() & already)} already have {CHRISTMAS_CAT['name']}.")
    print(f"{len(to_give)} would get it:")
    for user_id in sorted(to_give, key=lambda uid: names[uid].lower()):
        print(f"  {names[user_id]}  ({user_id})")

    if not to_give:
        return
    if not args.write:
        print("\nDry run: nothing was saved. Run again with --write to give it.")
        return
    backup = DB_PATH.with_name(f"cats.db.bak-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}")
    shutil.copy2(DB_PATH, backup)
    print(f"\nBacked up the database to {backup}")
    print(f"Gave {CHRISTMAS_CAT['name']} to {give_special_cat(db, to_give, CHRISTMAS_CAT)} people.")
    db.close()


if __name__ == "__main__":
    main()
