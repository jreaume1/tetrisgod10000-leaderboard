"""Start the bot: `python -m tetrisbot`, or `python -m tetrisbot --check` to test it without logging in."""
import argparse
import asyncio
import logging
import sys

from tetrisbot.cats.catalog import CUSTOM_CATS, SHOP_PROBLEMS
from tetrisbot.cats.inventory import Inventory
from tetrisbot.cats.rolls import CAT_CHANCES, missing_photos
from tetrisbot.client import TetrisBot
from tetrisbot.config import ASSETS_DIR, LOG_CHANNEL, LOG_PING_ROLE_ID, Secrets, load_secrets
from tetrisbot.logchannel import ChannelLogHandler


async def check() -> bool:
    """Load everything without logging in. Print problems and the command list; return True if all is well."""
    problems = [f"Warning: {cat['name']} uses assets/{cat['photo']}, which doesn't exist"
                for cat in missing_photos(CUSTOM_CATS, ASSETS_DIR)]
    problems += [f"Warning: {problem}" for problem in SHOP_PROBLEMS]
    total_chance = sum(chance for _, chance in CAT_CHANCES)
    if total_chance > 1:
        problems.append(f"Warning: custom cat chances add up to {total_chance:.3f}, more than 1; "
                        "some cats can never be rolled")
    for problem in problems:
        print(problem)

    bot = TetrisBot(Secrets(discord_token="check", cat_api_key="check"), inventory=Inventory(":memory:"))
    try:
        await bot.add_command_groups()
        print("Commands:", ", ".join(f"/{command.name}" for command in bot.tree.get_commands()))
    finally:
        await bot.cat_api.aclose()
        bot.inventory.close()
    return not problems


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="tetrisbot", description="Run Tetrisbot10000.")
    parser.add_argument("--check", action="store_true", help="load the bot and check it without logging in")
    args = parser.parse_args(argv)

    if args.check:
        if not asyncio.run(check()):
            sys.exit(1)
        return

    secrets = load_secrets()
    logging.getLogger("httpx").setLevel(logging.WARNING)  # don't log every TheCatAPI request
    # Everything logged (discord.py's and our own) also goes to the #bot-logs channel
    log_handler = ChannelLogHandler(LOG_CHANNEL, ping_role_id=LOG_PING_ROLE_ID)
    logging.getLogger().addHandler(log_handler)
    # root_logger: our own warnings get the same log format as discord.py's
    TetrisBot(secrets, log_handler=log_handler).run(secrets.discord_token, root_logger=True)


if __name__ == "__main__":
    main()
