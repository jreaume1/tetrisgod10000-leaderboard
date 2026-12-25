"""Shutting the bot down on a stop signal."""
import asyncio
import signal

from tetrisbot.cats.inventory import Inventory
from tetrisbot.client import TetrisBot
from tetrisbot.config import Secrets


async def test_repeated_stop_signals_close_the_bot_once() -> None:
    # The terminal and `uv run` both send Ctrl-C: a second close() would cut the first one's final post short
    bot = TetrisBot(Secrets(discord_token="x", cat_api_key="x"), inventory=Inventory(":memory:"))
    closes = 0

    async def fake_close() -> None:
        nonlocal closes
        closes += 1

    bot.close = fake_close
    try:
        bot.on_stop_signal(signal.SIGINT)
        bot.on_stop_signal(signal.SIGINT)  # before the first close() has even started
        await asyncio.sleep(0)
        bot.on_stop_signal(signal.SIGTERM)
        await asyncio.sleep(0)
        assert closes == 1
    finally:
        await bot.cat_api.aclose()
        bot.inventory.close()
