"""Shutting the bot down on a stop signal, and the bot's own cats."""
import asyncio
import signal

import httpx

from tetrisbot.cats.catalog import CUSTOM_CATS
from tetrisbot.cats.catapi import CatAPI
from tetrisbot.cats.inventory import Inventory
from tetrisbot.client import TetrisBot
from tetrisbot.config import TETRISBOT_USER_ID, Secrets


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


async def test_bot_always_has_every_cat(monkeypatch) -> None:
    breeds = None  # TheCatAPI is down at first

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if breeds is None else httpx.Response(
            200, json=[{"id": name, "name": name, "reference_image_id": "x"} for name in breeds])

    inventory = Inventory(":memory:")
    bot = TetrisBot(Secrets(discord_token="x", cat_api_key="x"), inventory=inventory,
                    cat_api=CatAPI("x", transport=httpx.MockTransport(handler)))
    try:
        every_cat = {cat["name"] for cat in CUSTOM_CATS}
        await bot.give_itself_every_cat()
        assert {cat.name for cat in inventory.collection(TETRISBOT_USER_ID)} == every_cat

        # Next start: TheCatAPI is back and there's a new cat. It gets those, and no second copy of the rest
        breeds = ["Bombay"]
        monkeypatch.setattr("tetrisbot.client.CUSTOM_CATS", [*CUSTOM_CATS, {"name": "New Cat", "tier": "shop"}])
        await bot.give_itself_every_cat()
        cats = inventory.collection(TETRISBOT_USER_ID)
        assert {cat.name for cat in cats} == every_cat | {"Bombay", "New Cat"}
        assert {cat.count for cat in cats} == {1}
        assert inventory.leaderboard() == [] and inventory.catfact_uses(TETRISBOT_USER_ID) == 0
    finally:
        await bot.cat_api.aclose()
        inventory.close()
