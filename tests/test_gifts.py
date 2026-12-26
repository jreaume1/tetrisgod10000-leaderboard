"""Tests for the special cats people get the first time they auction, sell, buy or trade."""
from types import SimpleNamespace

import discord
import pytest
from conftest import FakeInteraction, FakeMember

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME, SPECIAL_CATS
from tetrisbot.cats.inventory import Inventory
from tetrisbot.commands.auction import Auctions
from tetrisbot.commands.gifts import FIRST_TIME_CATS, give_first_time_cat
from tetrisbot.commands.shop import SellPanel, ShopPanel
from tetrisbot.commands.trade import TradeWindow

ALICE, BOB = FakeMember(1, "Alice"), FakeMember(2, "Bob")


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    for _ in range(100):
        inv.record(1, "Bombay", "common")
    yield inv
    inv.close()


def gifts(i):
    return [sent for sent in i.sent if "got a special cat" in (sent.content or "")]


async def test_first_sale(inventory):
    panel = SellPanel(inventory, FakeInteraction())
    for expected in (1, 0):  # only the first sale gives one
        panel.put("Bombay", 1)
        panel.refresh()
        i = FakeInteraction()
        await panel.yes.callback(i)
        assert len(gifts(i)) == expected
        if expected:
            assert i.last.content == "🎁 <@1> got a special cat for their first sale!" and not i.last.ephemeral
            assert i.last.file.filename == "seller_cat.jpg" and i.last.allowed_mentions.users is False
            assert "Photo: Takashi Hososhima" in i.last.embed.description
    assert inventory.find(1, "Seller Cat").count == 1
    assert inventory.leaderboard()[0].different == 2  # Bombay and Seller Cat: it counts on the leaderboard


async def test_first_auction(inventory):
    i = FakeInteraction(user=ALICE)
    await Auctions.cat_auction.callback(Auctions(SimpleNamespace(), inventory), i, "Bombay", 5)
    assert len(gifts(i)) == 1 and inventory.has(1, "Auction Cat")


async def test_first_bid(inventory):
    cog = Auctions(SimpleNamespace(), inventory)
    inventory.give_points(2, 1000)
    for expected in ("🎁 <@2> got a special cat for their first auction!", None):  # only the first one gives one
        await Auctions.cat_auction.callback(cog, FakeInteraction(user=ALICE), "Bombay", 5)
        (auction,) = inventory.open_auctions()
        i = FakeInteraction(user=BOB)
        await cog.bid(i, auction.id, 1)  # too low: a bid that doesn't count gives nothing
        assert not gifts(i)
        await cog.bid(i, auction.id, auction.next_bid)
        assert [gift.content for gift in gifts(i)] == ([expected] if expected else [])
        inventory.finish_auction(auction.id)
    assert inventory.find(2, "Auction Cat").count == 1


async def test_first_shop_cat(inventory):
    cube = CUSTOM_CAT_BY_NAME["Spinning Cat Cube"]
    inventory.sell(1, {}, cube["price"])
    panel = ShopPanel(inventory, FakeInteraction())
    panel.selected = cube
    i = FakeInteraction()
    await panel.buy.callback(i)
    assert [gift.how for gift in gifts(i)] == ["channel"] and inventory.has(1, "Marketplace Cat") and inventory.has(1, "Spinning Cat Cube")


async def test_first_trade_gives_both_players_one(inventory):
    for expected in ("🎁 <@1> and <@2> got a special cat for their first trade!", None):
        window = TradeWindow(inventory, ALICE, BOB)
        window.trade.put(1, "Bombay", 1)
        window.trade.ready = {1, 2}
        await window.confirm.callback(FakeInteraction(user=ALICE))
        i = FakeInteraction(user=BOB)
        await window.confirm.callback(i)
        assert [gift.content for gift in gifts(i)] == ([expected] if expected else [])
    assert inventory.has(1, "Trader Cat") and inventory.has(2, "Trader Cat")


async def test_problems_do_not_break_what_they_did(inventory, tmp_path):
    # Exactly these are the ones anyone can get, so the others (limited edition) stay hidden until someone has them
    assert set(FIRST_TIME_CATS) == {name for name, cat in SPECIAL_CATS.items() if "how_to_get" in cat}
    i = FakeInteraction()
    await give_first_time_cat(i, inventory, "Seller Cat", ALICE, assets_dir=tmp_path)  # the picture is missing
    assert not i.sent and not inventory.has(1, "Seller Cat")  # so they can still get it next time

    async def fail(*args, **kwargs):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="x"), "x")
    i.followup.send = fail
    await give_first_time_cat(i, inventory, "Seller Cat", ALICE)
    assert inventory.has(1, "Seller Cat")
