"""One-off: give Beta Cat (×1) to everyone who used /catfact during the beta.

A beta tester is anyone who ran /catfact before --before (default: now). They are
found in two places, so people from before the cat inventory existed count too:
  - the bot's own past /catfact replies in #cat-fact on Discord
  - the cat inventory database
People who already have Beta Cat are skipped, so running it twice is safe.

Run it on the bot server, from the project folder:
    uv run --only-group bot python -m scripts.give_beta_cat            # dry run: only shows who would get it
    uv run --only-group bot python -m scripts.give_beta_cat --write    # backs up cats.db, then gives it
"""
import argparse
import asyncio
import shutil
import sqlite3
from collections.abc import Callable, Collection
from datetime import datetime, timezone

import discord

from tetrisbot.cats.catalog import SPECIAL_CATS, CustomCat
from tetrisbot.config import INVENTORY_DB_PATH as DB_PATH
from tetrisbot.config import load_secrets

CHANNELS: set[str] = {"cat-fact"}  # where beta testers used /catfact
BETA_CAT = SPECIAL_CATS["Beta Cat"]


def is_catfact_reply(message: discord.Message, bot_id: int) -> bool:
    """True if this is the bot's reply to someone's /catfact (every one says "Your cat")."""
    if message.author.id != bot_id or message.interaction_metadata is None or not message.embeds:
        return False
    embed = message.embeds[0]
    return "Your cat" in f"{embed.title} {embed.description}"


async def users_from_discord(token: str, channels: Collection[str], matches: Callable[[discord.Message, int], bool],
                             before: datetime, after: datetime | None = None) -> dict[int, str]:
    """Who used the commands whose replies match, as {user ID: name}.

    Read the bot channels' history over Discord's API (no gateway login, so the running bot isn't affected).
    """
    client = discord.Client(intents=discord.Intents.none())
    await client.login(token)
    testers: dict[int, str] = {}
    try:
        async for guild in client.fetch_guilds():
            # Raw channel list: guild.fetch_channels() crashes on channel types discord.py doesn't know yet
            for data in await client.http.get_all_guild_channels(guild.id):
                if data["type"] != discord.ChannelType.text.value or data["name"] not in channels:
                    continue
                channel = client.get_partial_messageable(int(data["id"]), guild_id=guild.id)
                print(f"Reading #{data['name']} in {guild.name}...")
                async for message in channel.history(limit=None, before=before, after=after):
                    if matches(message, client.user.id):
                        user = message.interaction_metadata.user
                        testers[user.id] = user.name
    finally:
        await client.close()
    return testers


def testers_from_database(db: sqlite3.Connection, before: datetime) -> set[int]:
    """Everyone with a catch recorded before the cut-off."""
    rows = db.execute("SELECT DISTINCT user_id FROM found_cats WHERE first_found < ?",
                      (before.isoformat(),)).fetchall()
    return {user_id for (user_id,) in rows}


def give_special_cat(db: sqlite3.Connection, user_ids: set[int], cat: CustomCat) -> int:
    """Give a special cat ×1 to each user who doesn't have it yet. Returns how many got it."""
    now = datetime.now(timezone.utc).isoformat()
    with db:
        cursor = db.executemany(
            "INSERT INTO found_cats (user_id, cat_name, tier, count, first_found) VALUES (?, ?, ?, 1, ?) "
            "ON CONFLICT (user_id, cat_name) DO NOTHING",
            [(user_id, cat["name"], cat["tier"], now) for user_id in sorted(user_ids)])
    return cursor.rowcount


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="actually give the cat (default: dry run)")
    parser.add_argument("--before", help="only count people who used /catfact before this UTC time, "
                                         "e.g. 2026-12-20T00:00:00+00:00 (default: now)")
    parser.add_argument("--channels", nargs="+", metavar="NAME",
                        help=f"channel names to read (default: {sorted(CHANNELS)})")
    args = parser.parse_args()
    before = datetime.fromisoformat(args.before) if args.before else datetime.now(timezone.utc)
    if args.channels:
        CHANNELS.clear()
        CHANNELS.update(name.lstrip("#") for name in args.channels)

    names = asyncio.run(users_from_discord(load_secrets().discord_token, CHANNELS, is_catfact_reply, before))
    db = sqlite3.connect(DB_PATH)
    testers = set(names) | testers_from_database(db, before)
    already = {user_id for (user_id,) in db.execute(
        "SELECT user_id FROM found_cats WHERE cat_name = ?", (BETA_CAT["name"],))}
    to_give = testers - already

    print(f"\n{len(testers)} beta testers used /catfact before {before:%Y-%m-%d %H:%M} UTC. "
          f"{len(testers & already)} already have Beta Cat.")
    print(f"{len(to_give)} would get Beta Cat:")
    for user_id in sorted(to_give, key=lambda uid: names.get(uid, str(uid)).lower()):
        print(f"  {names.get(user_id, '(not found in channel history)')}  ({user_id})")

    if not to_give:
        return
    if not args.write:
        print("\nDry run: nothing was saved. Run again with --write to give it.")
        return
    backup = DB_PATH.with_name(f"cats.db.bak-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}")
    shutil.copy2(DB_PATH, backup)
    print(f"\nBacked up the database to {backup}")
    print(f"Gave Beta Cat to {give_special_cat(db, to_give, BETA_CAT)} people. They'll see it in /catinventory now.")
    db.close()


if __name__ == "__main__":
    main()
