"""One-off: add the cats people got from /catfact before the inventory existed.

It reads the bot's own past /catfact replies in the bot channels, works out who
got which cat, and adds those catches to the inventory database.

Run it on the bot server, from the project folder:
    uv run --only-group bot python -m scripts.backfill_cats            # dry run: only shows what it would add
    uv run --only-group bot python -m scripts.backfill_cats --write    # backs up cats.db, then adds them

Only replies sent before --before are counted (default: when the inventory went
live), so catches the bot already recorded are not counted twice.
"""
import argparse
import asyncio
import shutil
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import urlparse

import discord

from tetrisbot.cats.inventory import Inventory
from tetrisbot.cats.rolls import CAT_CHANCES
from tetrisbot.config import BOT_CHANNELS, load_secrets
from tetrisbot.config import INVENTORY_DB_PATH as DB_PATH

INVENTORY_WENT_LIVE = "2026-12-16T06:26:57+00:00"

RARE_CATS = [cat for cat, _ in CAT_CHANCES]  # every cat /catfact can roll
CHANNELS: set[str] = set(BOT_CHANNELS)
CAT_BY_PHOTO = {cat["photo"]: cat for cat in RARE_CATS}


def breed_from(text: str | None) -> str | None:
    """'**Your cat: Bombay**' -> 'Bombay'. None if the text has no breed after 'Your cat:'."""
    if not text or "Your cat:" not in text:
        return None
    breed = text.split("Your cat:", 1)[1].strip(" *")
    return breed or None


def parse_catch(message: discord.Message) -> tuple[int, str, str] | None:
    """Return (user ID, cat name, tier) if this message is a /catfact reply, otherwise None."""
    if not message.embeds or message.interaction_metadata is None:
        return None
    embed = message.embeds[0]
    if "Your cat" not in f"{embed.title} {embed.description}":
        return None  # e.g. an error message or another command's reply
    user_id = message.interaction_metadata.user.id

    # Rare cats: the photo is attached, so match it by filename
    filenames = [attachment.filename for attachment in message.attachments]
    if embed.image.url:
        filenames.append(PurePosixPath(urlparse(embed.image.url).path).name)
    for filename in filenames:
        if filename in CAT_BY_PHOTO:
            cat = CAT_BY_PHOTO[filename]
            return user_id, cat["name"], cat["tier"]

    # Normal cats: a TheCatAPI picture, with the breed in the title or description
    if embed.image.url and "thecatapi.com" in embed.image.url:
        breed = breed_from(embed.title) or breed_from(embed.description)
        if breed:
            return user_id, breed, "common"
    return None


async def collect(token: str, before: datetime) -> tuple[Counter, dict, dict, int]:
    """Read the bot channels' history over Discord's API (no gateway login, so the running bot isn't affected)."""
    client = discord.Client(intents=discord.Intents.none())
    await client.login(token)
    counts: Counter = Counter()          # (user ID, cat name, tier) -> how many
    first_found: dict = {}               # (user ID, cat name) -> earliest time
    user_names: dict = {}
    skipped = 0
    try:
        async for guild in client.fetch_guilds():
            # Raw channel list: guild.fetch_channels() crashes on channel types discord.py doesn't know yet
            for data in await client.http.get_all_guild_channels(guild.id):
                if data["type"] != discord.ChannelType.text.value or data["name"] not in CHANNELS:
                    continue
                channel = client.get_partial_messageable(int(data["id"]), guild_id=guild.id)
                print(f"Reading #{data['name']} in {guild.name}...")
                async for message in channel.history(limit=None, before=before, oldest_first=True):
                    if message.author.id != client.user.id:
                        continue
                    catch = parse_catch(message)
                    if catch is None:
                        if message.embeds and "Your cat" in f"{message.embeds[0].title} {message.embeds[0].description}":
                            skipped += 1  # a /catfact reply we couldn't identify
                        continue
                    user_id, name, _ = catch
                    counts[catch] += 1
                    found = message.created_at.isoformat()
                    first_found[(user_id, name)] = min(first_found.get((user_id, name), found), found)
                    user_names[user_id] = message.interaction_metadata.user.name
    finally:
        await client.close()
    return counts, first_found, user_names, skipped


def write(counts: Counter, first_found: dict) -> None:
    """Back up the database, then add the catches (adding to counts that already exist)."""
    backup = DB_PATH.with_name(f"cats.db.bak-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}")
    shutil.copy2(DB_PATH, backup)
    print(f"Backed up the database to {backup}")
    Inventory(DB_PATH).close()  # makes sure the catfact_uses table exists
    db = sqlite3.connect(DB_PATH)
    with db:
        for (user_id, name, tier), count in counts.items():
            db.execute("""
                INSERT INTO found_cats (user_id, cat_name, tier, count, first_found)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (user_id, cat_name) DO UPDATE SET
                    count = count + excluded.count,
                    first_found = min(first_found, excluded.first_found)
            """, (user_id, name, tier, count, first_found[(user_id, name)]))
            db.execute("INSERT INTO catfact_uses (user_id, uses) VALUES (?, ?) "
                       "ON CONFLICT (user_id) DO UPDATE SET uses = uses + excluded.uses", (user_id, count))
    db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="actually add the catches (default: dry run)")
    parser.add_argument("--before", default=INVENTORY_WENT_LIVE,
                        help=f"only count replies sent before this UTC time (default: {INVENTORY_WENT_LIVE})")
    parser.add_argument("--channels", nargs="+", metavar="NAME",
                        help=f"channel names to read (default: bot.py's BOT_CHANNELS, {sorted(CHANNELS)})")
    args = parser.parse_args()
    before = datetime.fromisoformat(args.before)
    if args.channels:
        CHANNELS.clear()
        CHANNELS.update(name.lstrip("#") for name in args.channels)

    counts, first_found, user_names, skipped = asyncio.run(collect(load_secrets().discord_token, before))

    print(f"\nFound {sum(counts.values())} past catches for {len(user_names)} people (before {before:%Y-%m-%d %H:%M} UTC):")
    for user_id, name in sorted(user_names.items(), key=lambda item: item[1].lower()):
        theirs = {cat: n for (uid, cat, _), n in counts.items() if uid == user_id}
        print(f"  {name}: " + ", ".join(f"{cat} ×{n}" for cat, n in sorted(theirs.items())))
    if skipped:
        print(f"Skipped {skipped} old /catfact replies that didn't say which cat it was.")

    if not args.write:
        print("\nDry run: nothing was saved. Run again with --write to add these.")
        return
    write(counts, first_found)
    print("Done. Restart isn't needed; /inventory reads the database each time.")


if __name__ == "__main__":
    main()
