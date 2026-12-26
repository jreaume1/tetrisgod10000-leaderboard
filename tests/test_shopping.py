"""Tests for shopping trips: the shop cats someone buys in a row share one message."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakeInteraction, sample_cat

from tetrisbot.cats.inventory import Inventory
from tetrisbot.commands import shopping
from tetrisbot.commands.shop import Shop

NOON = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)


@pytest.fixture
def cog(tmp_path, monkeypatch):
    monkeypatch.setattr(shopping, "DONE_SHOPPING_SECONDS", 0)
    inventory = Inventory(":memory:")
    inventory.give_points(1, 10_000)
    inventory.record(1, "Marketplace Cat", "special")  # so this isn't the first cat they buy
    for name in ("Bombay", "Bengal"):
        inventory.record(2, name, "common")  # someone to climb past
    yield Shop(inventory, assets_dir=tmp_path)
    inventory.close()


async def buy(cog, name, price, at=NOON):
    """Open /catshop, buy a cat and return the message about it."""
    photo = f"{name.lower()}.jpg"
    (cog.assets_dir / photo).write_bytes(b"x")
    opened, clicked = FakeInteraction(), FakeInteraction(created_at=at)
    await cog.cat_shop.callback(cog, opened)
    panel = opened.last.view
    panel.selected = sample_cat(name, "shop", price=price, photo=photo)
    await panel.buy.callback(clicked)
    return clicked.last


async def test_cats_bought_in_a_row_end_up_in_one_summary(cog):
    posts = [await buy(cog, name, price) for name, price in [("Puff", 200), ("Nuke", 1500), ("Boom", 200)]]
    assert [post.deleted for post in posts] == [True, True, False]
    summary = posts[-1]
    assert summary.content == "🛒 <@1> bought a shop cat for 200 points!"  # they might not be done yet
    await asyncio.sleep(0.01)
    assert summary.content == "🛒 <@1> bought 3 shop cats for 1,900 points!"
    assert summary.embed.description == "**1,500 points:** Nuke\n**200 points each:** Puff, Boom"
    assert summary.embed.fields[0].value == "**-1,900 points** · Remaining balance: **8,100**"
    assert summary.embed.thumbnail.url == "attachment://nuke.jpg" and summary.file.filename == "nuke.jpg"
    assert summary.embed.footer.text == ("You added 3 new cats to your collection!\n🐱 You now have 4 cats!\n"
                                         "📈 You climbed to #1 on the cat leaderboard!")


async def test_coming_back_soon_continues_the_trip(cog):
    first = await buy(cog, "Puff", 200)
    await asyncio.sleep(0.01)
    assert first.content == "🛒 <@1> bought a shop cat for 200 points!"  # one cat doesn't need a summary
    second = await buy(cog, "Boom", 300, NOON + timedelta(minutes=10))
    await asyncio.sleep(0.01)
    assert first.deleted and second.content == "🛒 <@1> bought 2 shop cats for 500 points!"
    third = await buy(cog, "Nuke", 400, NOON + timedelta(minutes=30))
    await asyncio.sleep(0.01)
    assert not second.deleted and third.content == "🛒 <@1> bought a shop cat for 400 points!"


async def test_a_restart_shows_the_summary_right_away(cog, monkeypatch):
    monkeypatch.setattr(shopping, "DONE_SHOPPING_SECONDS", 60)
    await buy(cog, "Puff", 200)
    last = await buy(cog, "Boom", 300)
    await cog.cog_unload()
    assert last.content == "🛒 <@1> bought 2 shop cats for 500 points!"
