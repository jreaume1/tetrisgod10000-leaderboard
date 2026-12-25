"""Tests for /cattradeup: the rules, the saved trade, and the panel."""
import random
import sqlite3
from math import isclose

import pytest
from conftest import FakeInteraction, FakeMember, FakeTextChannel

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME
from tetrisbot.cats.inventory import Inventory, NotEnoughSpares
from tetrisbot.cats.tradeup import TRADE_UPS, auto_fill, trade_up_odds
from tetrisbot.commands.tradeup import TradeUps


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    yield inv
    inv.close()


def give(inventory, name, tier, count):
    for _ in range(count):
        inventory.record(1, name, tier)


def test_no_trade_up_gives_a_legendary_or_special_cat():
    for tier in TRADE_UPS:
        odds = trade_up_odds(tier)
        assert isclose(sum(chance for _, chance in odds), 1)
        assert not {cat["tier"] for cat, _ in odds} & {"legendary", "special"}


def test_cats_with_a_low_weight_are_harder_to_trade_up_to():
    chances = {cat["name"]: chance for cat, chance in trade_up_odds("rare")}
    assert isclose(chances["Slungus"], chances["Pibble"] / 2)


def test_auto_fill_takes_one_of_each_before_a_second_of_any():
    spares = {"Bombay": 9, "Siamese": 2, "Persian": 1}
    assert auto_fill(spares, 2, {}) == {"Bombay": 1, "Siamese": 1}
    assert auto_fill(spares, 5, {}) == {"Bombay": 2, "Siamese": 2, "Persian": 1}
    assert auto_fill(spares, 8, {}) == {"Bombay": 5, "Siamese": 2, "Persian": 1}


def test_auto_fill_uses_rarer_cats_as_a_last_resort():
    spares = {"EVUL FROG": 9, "Shrimp": 4, "Turkuś Cat": 3}  # the most spares, but the rarest of the three
    assert auto_fill(spares, 7, {}) == {"Shrimp": 4, "Turkuś Cat": 3}
    assert auto_fill(spares, 10, {}) == {"Shrimp": 4, "Turkuś Cat": 3, "EVUL FROG": 3}
    assert auto_fill(spares, 5, {"Shrimp": 2}) == {"Turkuś Cat": 3, "Shrimp": 2}  # even before cats they set themselves


def test_trade_up_is_all_or_nothing_and_keeps_one(inventory):
    give(inventory, "Bombay", "common", 5)
    give(inventory, "Siamese", "common", 2)
    with pytest.raises(NotEnoughSpares):
        inventory.trade_up(1, {"Bombay": 4, "Siamese": 2}, "Monty", "uncommon")  # would use up every Siamese
    assert inventory.find(1, "Bombay").count == 5 and not inventory.has(1, "Monty")
    assert inventory.trade_up(1, {"Bombay": 4, "Siamese": 1}, "Monty", "uncommon") == 1
    assert (inventory.find(1, "Bombay").count, inventory.find(1, "Siamese").count) == (1, 1)
    assert inventory.leaderboard()[0].caught == 7  # trading doesn't change "used /catfact N times"


def test_catfact_uses_filled_in_from_an_old_database(tmp_path):
    path = tmp_path / "cats.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE found_cats (user_id INTEGER NOT NULL, cat_name TEXT NOT NULL, tier TEXT NOT NULL, "
               "count INTEGER NOT NULL DEFAULT 1, first_found TEXT NOT NULL, PRIMARY KEY (user_id, cat_name))")
    db.executemany("INSERT INTO found_cats VALUES (1, ?, ?, ?, '2026-12-20T00:00:00+00:00')",
                   [("Bombay", "common", 7), ("Beta Cat", "special", 1)])
    db.commit()
    db.close()
    for _ in range(2):  # opening it again doesn't count anything twice
        inv = Inventory(path)
        assert inv.leaderboard()[0].caught == 7
        inv.close()


async def open_panel(inventory, won="Slungus"):
    i = FakeInteraction()
    cog = TradeUps(inventory, roll=lambda tier: CUSTOM_CAT_BY_NAME[won])
    await cog.cat_trade_up.callback(cog, i)
    assert i.last.ephemeral
    return i.last.view


async def test_panel_trades_once_even_on_a_double_click(inventory):
    give(inventory, "Shrimp", "rare", 21)
    panel = await open_panel(inventory)
    await panel.tier_buttons[2].callback(FakeInteraction())
    assert panel.confirm.disabled
    i = FakeInteraction()
    await panel.auto_fill.callback(i)
    assert panel.chosen == {"Shrimp": 10} and not panel.confirm.disabled
    assert "???: " in i.last.embed.fields[2].value and "Slungus" not in i.last.embed.fields[2].value

    first, second = FakeInteraction(), FakeInteraction()
    await panel.confirm.callback(first)
    await panel.confirm.callback(second)
    assert inventory.find(1, "Shrimp").count == 11
    assert inventory.find(1, "Slungus").count == 1
    assert first.last.how == "followup" and not first.last.ephemeral
    assert first.last.embed.footer.text.startswith("You added a new cat")
    assert second.last.how == "edit"


async def test_choosing_how_many_of_each_cat(inventory):
    for name, count in [("Shrimp", 9), ("Turkuś Cat", 5), ("Money Spread Cat", 4), ("Chicken Pingus", 1)]:
        give(inventory, name, "rare", count)
    give(inventory, "Bombay", "common", 4)
    panel = await open_panel(inventory)

    async def click(button):
        i = FakeInteraction()
        await button.callback(i)
        return i.last.embed
    await click(panel.tier_buttons[2])
    assert [option.label for option in panel.picker.options] == ["Shrimp", "Turkuś Cat", "Money Spread Cat"]  # no single cats
    panel.pick(["Shrimp"])
    await panel.set_amount(FakeInteraction(), "3")
    await click(panel.one_more)
    assert panel.chosen == {"Shrimp": 4}
    await click(panel.one_less)
    panel.pick(["Turkuś Cat"])
    i = FakeInteraction()
    await panel.set_amount(i, "9")  # only 4 are spare
    assert panel.chosen == {"Shrimp": 3, "Turkuś Cat": 4} and "4 Turkuś Cat at most" in i.last.embed.description

    await click(panel.tier_buttons[0])  # looking at another tier keeps what's in
    await click(panel.tier_buttons[2])
    assert panel.chosen == {"Shrimp": 3, "Turkuś Cat": 4} and panel.confirm.disabled
    panel.take_out_cat("Turkuś Cat")
    panel.put("Turkuś Cat", 2)
    await click(panel.auto_fill)  # fills the 5 empty places, using cats that aren't in yet first
    assert panel.chosen == {"Shrimp": 4, "Turkuś Cat": 3, "Money Spread Cat": 3} and not panel.confirm.disabled
    await click(panel.confirm)
    assert (inventory.find(1, "Shrimp").count, inventory.find(1, "Turkuś Cat").count) == (5, 2)


async def test_cannot_put_in_more_than_the_trade_up_takes(inventory):
    give(inventory, "Shrimp", "rare", 30)
    give(inventory, "Turkuś Cat", "rare", 3)
    panel = await open_panel(inventory)
    await panel.tier_buttons[2].callback(FakeInteraction())
    panel.pick(["Shrimp"])
    await panel.all_of_them.callback(FakeInteraction())
    assert panel.chosen == {"Shrimp": 10} and panel.one_more.disabled
    panel.pick(["Turkuś Cat"])
    assert panel.chosen == {"Shrimp": 10} and "All 10 cats are in already" in panel.note


async def test_wrong_channel(inventory):
    i = FakeInteraction(channel=FakeTextChannel("general"))
    cog = TradeUps(inventory)
    await cog.cat_trade_up.callback(cog, i)
    assert i.last.view is None and i.last.ephemeral


async def test_auto_fill_never_uses_a_cat_they_only_have_one_of(inventory):
    rng = random.Random(1)
    traded = 0
    for user_id in range(1, 61):
        for tier in TRADE_UPS:
            for n in range(12):
                for _ in range(rng.choice([1, 1, 1, 2, 3, 6])):
                    inventory.record(user_id, f"{tier} {n}", tier)
        i = FakeInteraction(user=FakeMember(user_id))
        await TradeUps.cat_trade_up.callback(TradeUps(inventory), i)
        panel = i.last.view
        for button in panel.tier_buttons:
            await button.callback(FakeInteraction(user=i.user))
            before = {cat.name: cat.count for cat in inventory.collection(user_id)}
            await panel.auto_fill.callback(FakeInteraction(user=i.user))
            assert all(before[name] > count for name, count in panel.chosen.items())  # so never a single, or the last one
            if not panel.confirm.disabled:
                await panel.confirm.callback(FakeInteraction(user=i.user))
                traded += 1
            after = {cat.name: cat.count for cat in inventory.collection(user_id)}
            assert all(after[name] >= 1 for name in before)
    assert traded > 50
