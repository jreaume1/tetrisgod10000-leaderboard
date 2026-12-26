"""Tests for cat points: selling, the daily streak, the shop and its JSON file."""
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import FakeInteraction, FakeMember, FakeTextChannel

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME
from tetrisbot.cats.inventory import CantBuy, CantUndo, Inventory, Wallet
from tetrisbot.cats.points import (
    CATFACT_BONUSES,
    CATFACT_COST,
    SELL_VALUE,
    cat_day,
    next_bonus,
    next_cat_day,
    sell_value,
    wait_text,
)
from tetrisbot.cats.shop_cats import load_shop_cats
from tetrisbot.cats.tradeup import TRADE_UPS, trade_up_odds
from tetrisbot.commands import shop
from tetrisbot.commands.shop import Shop
from tetrisbot.commands.undopurchase import UndoPurchases
from tetrisbot.commands.undosale import UndoSales
from tetrisbot.config import GIVE_CAT_ROLES

TODAY = date(2026, 12, 20)  # the day FakeInteraction happens on
GOLDEN = {"name": "Golden Cat", "title": "Your cat: Golden Cat!", "photo": "golden_cat.jpg", "category": "famous",
          "price": 1000, "uses_needed": 3, "cats_needed": 3, "facts": ["Shiny."]}


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    yield inv
    inv.close()


def give(inventory, name, tier, count):
    for _ in range(count):
        inventory.record(1, name, tier)


def test_rarer_cats_sell_for_more():
    assert sell_value("Bombay", "common") == 25
    assert sell_value("Pingus", "legendary") == 5000


def test_trading_up_never_makes_points():
    for tier, trade in TRADE_UPS.items():
        average = sum(chance * sell_value(cat["name"], cat["tier"]) for cat, chance in trade_up_odds(tier))
        assert average < trade.cost * SELL_VALUE[tier]


def test_bonuses_never_get_worse_per_use():
    goals = list(CATFACT_BONUSES)
    per_use = [CATFACT_BONUSES[goal] / (goal - before) for before, goal in zip([0, *goals], goals)]
    assert goals == [25, 50, 100, 250, 500, 750, 1000] and per_use == sorted(per_use)
    assert (next_bonus(0), next_bonus(25), next_bonus(1000)) == ((25, 100), (50, 200), None)


def test_streak(inventory):
    days = [TODAY + timedelta(days=n) for n in range(9)]
    assert [inventory.check_in(1, day) for day in days] == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert inventory.check_in(1, days[-1]) is None  # once a day
    assert inventory.wallet(1, days[-1]) == Wallet(25 * (1 + 2 + 3 + 4 + 5 + 6 + 7 + 7 + 7), 9)
    assert inventory.wallet(1, days[-1] + timedelta(days=2)).streak == 0
    assert inventory.check_in(1, days[-1] + timedelta(days=2)) == 1  # missed a day


def test_days_change_at_midnight_utc():
    assert cat_day(datetime(2026, 12, 20, 23, 59, tzinfo=timezone.utc)) == TODAY
    assert cat_day(datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc)) == TODAY + timedelta(days=1)


async def open_sell_panel(inventory):
    i = FakeInteraction()
    await Shop.sell_cats.callback(Shop(inventory), i)
    return i.last.view


async def test_selling_a_chosen_number_of_each_cat(inventory):
    inventory.record(1, "Seller Cat", "special")  # so this isn't their first sale
    for name, tier, count in [("Bombay", "common", 5), ("Siamese", "common", 1), ("EVUL FROG", "rare", 3)]:
        give(inventory, name, tier, count)
    panel = await open_sell_panel(inventory)
    assert [option.label for option in panel.picker.options] == ["Bombay"]  # Siamese is their only one
    panel.pick(["Bombay"])
    await panel.set_amount(FakeInteraction(), "3")
    await panel.tier_buttons[2].callback(FakeInteraction())
    panel.pick(["EVUL FROG"])  # one sale can mix tiers
    await panel.show(FakeInteraction())
    assert panel.chosen == {"Bombay": 3, "EVUL FROG": 1}
    assert panel.confirm.label == "Review sale (675 points)"
    i = FakeInteraction()
    await panel.confirm.callback(i)
    assert i.last.embed.title == "Review your sale" and "4 cats for **675** points" in i.last.embed.description
    assert i.last.embed.fields[0].value == "Bombay ×3, EVUL FROG ×1" and panel.children == [panel.go_back, panel.yes]
    assert inventory.wallet(1, TODAY).points == 0  # nothing is sold until they say yes
    first, second = FakeInteraction(), FakeInteraction()
    await panel.yes.callback(first)
    await panel.yes.callback(second)  # the second click of a double click sells nothing
    assert first.last.content == "<@1> sold 4 cats for 675 points 💰"
    assert first.last.how == "channel"  # a followup is a reply to their panel: "Original message was deleted" to others
    assert first.last.allowed_mentions.users is False
    assert [sent.how for sent in second.sent] == ["edit"]
    assert (inventory.find(1, "Bombay").count, inventory.find(1, "EVUL FROG").count) == (2, 2)
    assert inventory.wallet(1, TODAY).points == 675
    assert inventory.leaderboard()[0].caught == 9  # selling doesn't change "used /catfact N times"


async def open_undo_panel(inventory):
    i = FakeInteraction(user=FakeMember(9, "Mod", admin=True))
    await UndoSales.undo_sale.callback(UndoSales(inventory), i, FakeMember(1, "Alice"))
    assert i.last.ephemeral
    return i.last.view


async def test_undoing_a_sale(inventory):
    give(inventory, "Bombay", "common", 5)
    give(inventory, "Shrimp", "rare", 3)
    inventory.sell(1, {"Bombay": 1}, 25)
    inventory.sell(1, {"Bombay": 2, "Shrimp": 2}, 650)
    inventory.trade(1, {"Shrimp": 1}, 2, {})  # their last one, so it has to come back as a new cat
    panel = await open_undo_panel(inventory)  # opens on the newest sale
    assert panel.override not in panel.children
    for _ in range(2):  # the second click of a double click must not undo the older sale
        await panel.undo.callback(FakeInteraction())
    assert (inventory.find(1, "Bombay").count, inventory.find(1, "Shrimp")[:2]) == (4, ("rare", 2))
    assert inventory.wallet(1, TODAY).points == 25
    assert [sale.points for sale in inventory.sales(1, 25)] == [25]


async def test_undoing_a_sale_after_the_points_are_spent(inventory):
    give(inventory, "Bombay", "common", 5)
    inventory.sell(1, {"Bombay": 4}, 100)
    inventory.buy(1, "Golden Cat", "shop", 60)
    panel = await open_undo_panel(inventory)
    assert panel.undo.disabled and panel.override.label == "Override: undo anyway (-60 points)"
    i = FakeInteraction()
    await panel.undo.callback(i)  # e.g. they bought it while the panel was open
    assert "nothing was undone" in i.last.embed.description
    assert (inventory.find(1, "Bombay").count, inventory.wallet(1, TODAY).points) == (1, 40)
    await panel.override.callback(FakeInteraction())
    assert (inventory.find(1, "Bombay").count, inventory.wallet(1, TODAY).points) == (5, -60)
    assert inventory.has(1, "Golden Cat") and not inventory.sales(1, 25)


async def test_adding_every_duplicate_when_there_are_many(inventory):
    for n in range(40):
        give(inventory, f"Breed {n:02d}", "common", 3)
    panel = await open_sell_panel(inventory)
    await panel.add_all.callback(FakeInteraction())
    assert sum(panel.chosen.values()) == 80 and panel.add_all.disabled
    assert len(panel.take_out_picker.options) == 25  # the most a menu can list, so it goes by page
    await panel.next_page.callback(FakeInteraction())
    assert [option.label for option in panel.take_out_picker.options] == [f"Breed {n}" for n in range(25, 40)]
    inventory.trade(1, {"Breed 30": 3}, 2, {})  # gone, in a trade they had open
    for _ in range(2):  # it asks first, and a double click doesn't count as a yes
        i = FakeInteraction()
        await panel.confirm.callback(i)
        assert "every duplicate you have**: 78 cats" in i.last.embed.description
        assert panel.children == [panel.go_back, panel.yes] and inventory.wallet(1, TODAY).points == 0
    await panel.go_back.callback(FakeInteraction())
    assert sum(panel.chosen.values()) == 78 and panel.confirm in panel.children and panel.yes not in panel.children
    await panel.confirm.callback(FakeInteraction())
    for _ in range(2):  # a second click on "Yes" sells nothing more
        await panel.yes.callback(FakeInteraction())
    assert inventory.wallet(1, TODAY).points == 78 * 25
    assert {cat.count for cat in inventory.collection(1)} == {1}  # still one of each


async def test_warns_when_a_whole_tier_goes(inventory):
    give(inventory, "Bombay", "common", 3)
    give(inventory, "Shrimp", "rare", 3)
    panel = await open_sell_panel(inventory)
    panel.put("Bombay", 1)
    await panel.show(FakeInteraction())
    i = FakeInteraction()
    await panel.confirm.callback(i)
    assert i.last.embed.description == "This sells 1 cat for **25** points."  # one cat of several, so no warning
    await panel.yes.callback(FakeInteraction())
    assert inventory.find(1, "Bombay").count == 2
    await panel.tier_buttons[2].callback(FakeInteraction())
    await panel.add_all.callback(FakeInteraction())
    i = FakeInteraction()
    await panel.confirm.callback(i)
    assert "every rare duplicate you have**: 2 cats" in i.last.embed.description
    inventory.trade(1, {"Shrimp": 2}, 2, {})  # traded away while it was asking
    await panel.yes.callback(i)
    assert "nothing was sold" in i.last.embed.description and inventory.wallet(1, TODAY).points == 25


@pytest.fixture
def golden_cat(monkeypatch, tmp_path):
    """A shop that sells just the Golden Cat."""
    cat = {**GOLDEN, "tier": "shop"}
    (tmp_path / cat["photo"]).write_bytes(b"x")
    monkeypatch.setitem(CUSTOM_CAT_BY_NAME, cat["name"], cat)
    monkeypatch.setattr(shop, "SHOP_CATS", [cat])
    return tmp_path


async def test_shop_panel(inventory, golden_cat):
    inventory.record(1, "Marketplace Cat", "special")  # so this isn't the first cat they buy
    cog = Shop(inventory, assets_dir=golden_cat)
    i = FakeInteraction()
    await cog.cat_shop.callback(cog, i)
    panel = i.last.view
    panel.selected = CUSTOM_CAT_BY_NAME["Golden Cat"]
    inventory.sell(1, {}, 1500)
    embed = panel.refresh()
    assert panel.buy.disabled  # enough points, but it takes 3 /catfact uses and 3 different cats to unlock
    assert "**Golden Cat**: 1,000 points · 🔒 0/3 catfacts · 🔒 1/3 cats" in embed.fields[0].value.splitlines()
    assert "1,000 points · 🔒 0/3 catfacts · 🔒 1/3 cats" in [option.description for option in panel.picker.options]
    give(inventory, "Bombay", "common", 3)
    assert "**Golden Cat**: 1,000 points · 🔒 2/3 cats" in panel.refresh().fields[0].value and panel.buy.disabled
    inventory.record(1, "Seller Cat", "special")

    first, second = FakeInteraction(), FakeInteraction()
    await panel.buy.callback(first)
    await panel.buy.callback(second)
    assert first.last.how == "channel" and first.last.file.filename == "golden_cat.jpg"
    assert "**-1,000 points** · Remaining balance: **500**" in [field.value for field in first.last.embed.fields]
    assert second.last.how == "edit"
    assert inventory.wallet(1, TODAY).points == 500
    assert inventory.find(1, "Golden Cat").tier == "shop"
    assert inventory.catfact_uses(1) == 3  # buying isn't a /catfact use


async def test_shop_sorting_and_categories(inventory, monkeypatch):
    cats = [{**GOLDEN, "name": name, "category": category, "price": price, "tier": "shop"}
            for name, category, price in [("Puff", "silly", 250), ("Boom", "exploding", 1500), ("Nuke", "exploding", 8000)]]
    monkeypatch.setattr(shop, "SHOP_CATS", cats)
    panel = shop.ShopPanel(inventory, FakeInteraction())
    panel.refresh()
    assert [option.label for option in panel.picker.options] == ["Puff", "Boom", "Nuke"]
    assert [option.value for option in panel.category_picker.options] == ["all", "exploding", "silly"]  # no empty ones
    await panel.sort.callback(FakeInteraction())
    assert [option.label for option in panel.picker.options] == ["Nuke", "Boom", "Puff"]
    panel.selected = cats[0]
    panel.category_picker._values = ["exploding"]
    i = FakeInteraction()
    await panel.category_picker.callback(i)
    assert [option.label for option in panel.picker.options] == ["Nuke", "Boom"]  # still high to low
    assert i.last.embed.fields[0].name == "💥 Exploding cats:" and "Puff" not in i.last.embed.fields[0].value
    assert panel.selected is None and panel.buy.disabled


async def test_shop_pages(inventory, monkeypatch):
    monkeypatch.setattr(shop, "SHOP_CATS", [{**GOLDEN, "name": f"Cat {n}", "price": n, "tier": "shop"} for n in range(1, 31)])
    panel = shop.ShopPanel(inventory, FakeInteraction())
    panel.refresh()
    assert len(panel.picker.options) == 25 and panel.previous_page.disabled
    i = FakeInteraction()
    await panel.next_page.callback(i)
    assert [option.label for option in panel.picker.options] == [f"Cat {n}" for n in range(26, 31)]
    assert "page 2 of 2" in i.last.embed.fields[0].name and panel.next_page.disabled
    await panel.sort.callback(FakeInteraction())
    assert panel.page == 0 and panel.picker.options[0].label == "Cat 30"


def test_buying_needs_the_points(inventory):
    inventory.sell(1, {}, 999)
    with pytest.raises(CantBuy):
        inventory.buy(1, "Golden Cat", "shop", 1000)
    assert inventory.wallet(1, TODAY).points == 999 and not inventory.has(1, "Golden Cat")


async def test_undoing_a_purchase(inventory):
    cog = UndoPurchases(inventory)
    i = FakeInteraction()
    await cog.undo_purchase.callback(cog, i, FakeMember(2, "Bob"))
    assert "no purchases" in i.last.embed.description and i.last.ephemeral
    inventory.give_points(2, 1000)
    inventory.buy(2, "Golden Cat", "shop", 300)
    inventory.buy(2, "Knife Cat", "shop", 250)
    await cog.undo_purchase.callback(cog, i, FakeMember(2, "Bob"))
    panel = i.last.view
    assert [option.label for option in panel.picker.options] == ["Knife Cat", "Golden Cat"]  # starts on the newest
    await panel.undo.callback(FakeInteraction())
    await panel.undo.callback(FakeInteraction())  # the second click of a double click undoes nothing
    assert not inventory.has(2, "Knife Cat") and inventory.has(2, "Golden Cat")
    assert inventory.wallet(2, TODAY).points == 700
    inventory.buy(2, "Knife Cat", "shop", 250)  # they can buy it again

    golden = inventory.purchases(2, 25)[1]
    inventory.record(1, "Bombay", "common")
    inventory.trade(2, {"Golden Cat": 1}, 1, {"Bombay": 1})
    panel.purchase_id = golden.id
    assert "traded or auctioned away" in panel.refresh().description and panel.undo.disabled
    with pytest.raises(CantUndo):  # no refund for a cat someone else has now
        inventory.undo_purchase(golden.id)
    assert inventory.wallet(2, TODAY).points == 450 and golden in inventory.purchases(2, 25)


async def test_giving_cat_points(inventory):
    cog = Shop(inventory)
    i = FakeInteraction()
    await cog.give_cat_points.callback(cog, i, FakeMember(2, "Bob"), 1500)
    assert i.last.content == "🎁 <@2> received **1,500** cat points!" and not i.last.ephemeral
    assert inventory.wallet(2, TODAY).points == 1500 and inventory.sales(2, 25) == []
    await cog.give_cat_points.callback(cog, i, FakeMember(2, "Bob"), -2000)  # negative takes points, even below zero
    assert i.last.content == "💸 <@2> lost **2,000** cat points!" and inventory.wallet(2, TODAY).points == -500
    await cog.give_cat_points.callback(cog, i, FakeMember(2, "Bob"), 0)
    assert i.last.ephemeral and inventory.wallet(2, TODAY).points == -500
    for command in (Shop.give_cat_points, UndoPurchases.undo_purchase):  # hidden from everyone but admins, and checked
        assert command.default_permissions.administrator and command.checks


def test_wait_until_the_next_day():
    moment = datetime(2026, 12, 21, 1, 47, 30, tzinfo=timezone.utc)
    assert next_cat_day(moment) == datetime(2026, 12, 22, tzinfo=timezone.utc)
    assert wait_text(next_cat_day(moment) - moment) == "22 hours and 13 minutes"
    assert next_cat_day(datetime(2027, 7, 1, 12, tzinfo=timezone.utc)) == datetime(2027, 7, 2, tzinfo=timezone.utc)
    assert [wait_text(timedelta(seconds=s)) for s in (5, 3600, 86400)] == ["1 minute", "1 hour", "24 hours"]


async def test_daily_cat_points(inventory):
    cog = Shop(inventory)
    i = FakeInteraction(created_at=datetime(2026, 12, 20, 17, tzinfo=timezone.utc))
    await cog.daily_cat_points.callback(cog, i)
    assert not i.last.ephemeral and i.last.content == (
        "🔥 Day 1 of your streak: **+25 points**! You have **25** points now.\n"
        "Come back in **7 hours** (at <t:1797811200:t>) for **+50 points**.")
    await cog.daily_cat_points.callback(cog, i)
    assert i.last.ephemeral and i.last.content == (
        "⏳ You already got your daily cat points. You can use /dailycatpoints again in **7 hours** (at <t:1797811200:t>) "
        "for **+50 points**.")
    assert inventory.wallet(1, TODAY) == Wallet(25, 1)
    i = FakeInteraction(created_at=datetime(2026, 12, 21, tzinfo=timezone.utc))  # midnight UTC
    await cog.daily_cat_points.callback(cog, i)
    assert i.last.content.startswith("🔥 Day 2 of your streak: **+50 points**! You have **75** points now.")


def at(hour, minute=0):
    """A time on TODAY in UTC. Hour 24 and up is the next day."""
    return datetime(2026, 12, 20, tzinfo=timezone.utc) + timedelta(hours=hour, minutes=minute)


def clock(moment):
    return f"(at <t:{int(moment.timestamp())}:t>)"


async def meow(inventory, moment, user_id=1):
    """Use /meow at this moment and return the bot's reply."""
    cog = Shop(inventory)
    i = FakeInteraction(user=FakeMember(user_id), created_at=moment)
    await cog.meow.callback(cog, i)
    return i.last


async def test_meow(inventory):
    said = await meow(inventory, at(18))
    assert not said.ephemeral and said.content == (
        "😺 Meow! **+125 points**. You have **125** points now.\n"
        "You can /meow **2** more times today.")
    inventory.give_points(1, -CATFACT_COST)  # a /catfact
    said = await meow(inventory, at(19))
    assert said.content.endswith("\nYou can /meow **1** more time today.")
    said = await meow(inventory, at(20))
    assert not said.ephemeral
    assert said.content.endswith(f"\nThat was your last /meow today. You get 3 more in **4 hours** {clock(at(24))}.")
    said = await meow(inventory, at(22))
    assert (said.content, said.ephemeral) == (
        f"😿 You've used all 3 of your /meows for today. You get 3 more in **2 hours** {clock(at(24))}.", True)
    assert inventory.wallet(1, TODAY).points == 3 * 125 - 25
    said = await meow(inventory, at(24))  # midnight UTC
    assert "\nYou can /meow **2** more times today" in said.content


async def test_meow_again_within_an_hour_is_refused(inventory):
    await meow(inventory, at(12))
    said = await meow(inventory, at(12, 18))
    assert (said.content, said.ephemeral) == (f"⏳ Your next /meow can be used in **42 minutes** {clock(at(13))}.", True)
    assert inventory.wallet(1, TODAY).points == 125
    said = await meow(inventory, at(13))  # being refused didn't start the hour again or use one up
    assert "\nYou can /meow **1** more time today" in said.content
    assert (await meow(inventory, at(13), user_id=2)).content.startswith("😺 Meow!")  # everyone has their own hour


async def test_meow_in_the_wrong_channel_does_not_count(inventory):
    cog = Shop(inventory)
    await cog.meow.callback(cog, FakeInteraction(channel=FakeTextChannel("general"), created_at=at(12)))
    assert "\nYou can /meow **2** more times today" in (await meow(inventory, at(12))).content


async def test_meow_hour_carries_over_midnight(inventory):
    said = await meow(inventory, at(23, 30))  # their first today, but the hour ends tomorrow
    assert said.content.endswith(f"\nThat was your last /meow today. You get 3 more in **1 hour** {clock(at(24, 30))}.")
    said = await meow(inventory, at(23, 40))
    assert said.content == f"⏳ Your next /meow can be used in **50 minutes** {clock(at(24, 30))}."
    said = await meow(inventory, at(24, 10))
    assert said.content == f"⏳ Your next /meow can be used in **20 minutes** {clock(at(24, 30))}."
    assert "\nYou can /meow **2** more times today" in (await meow(inventory, at(24, 30))).content


async def test_meow_only_promises_what_fits_before_midnight(inventory):
    said = await meow(inventory, at(22, 15))  # 23:15 is still today, but the one after it isn't
    assert "\nYou can /meow **1** more time today" in said.content
    for moment in (at(21, 30), at(22, 30), at(23, 30)):
        said = await meow(inventory, moment, user_id=2)
    assert said.content.endswith(f"You get 3 more in **1 hour** {clock(at(24, 30))}.")  # not in 30 minutes, at midnight


async def test_meow_hour_works_with_an_older_database_and_after_a_restart(tmp_path):
    path = tmp_path / "cats.db"
    db = sqlite3.connect(path)  # how the first version of /meow saved them
    db.execute("CREATE TABLE meows (user_id INTEGER PRIMARY KEY, day TEXT NOT NULL, uses INTEGER NOT NULL)")
    db.executemany("INSERT INTO meows VALUES (?, '2026-12-20', ?)", [(1, 1), (2, 3)])
    db.commit()
    db.close()
    inv = Inventory(path)
    assert "\nYou can /meow **1** more time today" in (await meow(inv, at(12))).content  # today's first still counts
    said = await meow(inv, at(12), user_id=2)
    assert said.content == (
        f"😿 You've used all 3 of your /meows for today. You get 3 more in **12 hours** {clock(at(24))}.")
    inv.close()
    inv = Inventory(path)
    assert (await meow(inv, at(12, 30))).content == f"⏳ Your next /meow can be used in **30 minutes** {clock(at(13))}."
    inv.close()


async def test_cat_points(inventory):
    cog = Shop(inventory)
    i = FakeInteraction()
    await cog.cat_points.callback(cog, i)
    assert (i.last.content, i.last.ephemeral) == ("You have **0** points", True)
    inventory.sell(1, {}, 1225)
    inventory.check_in(1, cat_day(i.created_at))
    await cog.cat_points.callback(cog, i)
    assert i.last.content == "You have **1,250** points · 🔥 1-day streak"


async def test_only_mods_see_someone_elses_cat_points(inventory):
    cog = Shop(inventory)
    alice, bob = FakeMember(1, "Alice"), FakeMember(2, "Bob")
    inventory.give_points(2, 1500)
    i = FakeInteraction(user=alice)
    await cog.cat_points.callback(cog, i, bob)
    assert i.last.ephemeral and i.last.content == (
        "🚫 Only the Pingus, Pingus HR, HR Department and Developer roles can see someone else's cat points.")
    await cog.cat_points.callback(cog, i, alice)  # picking yourself is fine
    assert i.last.content == "You have **0** points"
    i = FakeInteraction(user=FakeMember(3, "Mod", tuple(GIVE_CAT_ROLES.values())[:1]))
    await cog.cat_points.callback(cog, i, bob)
    assert (i.last.content, i.last.ephemeral) == ("<@2> has **1,500** points", True)


async def test_point_leaderboard(inventory):
    cog = Shop(inventory)
    i = FakeInteraction()
    await cog.point_leaderboard.callback(cog, i)
    assert i.last.content == "Nobody has any cat points yet. Try /dailycatpoints!"
    for user_id in range(1, 13):
        inventory.sell(user_id, {}, 1000 * user_id)
    inventory.buy(12, "Golden Cat", "shop", 12000)  # spent it all, so they're off the board
    await cog.point_leaderboard.callback(cog, i)
    assert i.last.embed.description.startswith("🥇 <@11>: **11,000** points\n🥈 <@10>")
    assert i.last.embed.footer.text == "Page 1 of 2 · You're #11 with 1,000 points"
    assert i.last.allowed_mentions.users is False and not i.last.ephemeral
    await cog.point_leaderboard.callback(cog, i, 3)
    assert (i.last.content, i.last.ephemeral) == ("The cat point leaderboard only has 2 pages.", True)
    inventory.give_points(13, -1_000_000)  # /givecatpoints can put someone below zero; they rank last
    await cog.point_leaderboard.callback(cog, i, 2)
    assert i.last.embed.description == "11. <@1>: **1,000** points\n12. <@13>: **-1,000,000** points"


def test_shop_file_skips_broken_cats(tmp_path):
    path = tmp_path / "shop_cats.json"
    path.write_text(json.dumps({"cats": [
        GOLDEN, {**GOLDEN, "name": "Pingus"}, {"name": "No Price"}, {**GOLDEN, "name": "Typo", "prise": 5},
        {**GOLDEN, "name": "Lost", "category": "explodey"}]}))
    cats, problems = load_shop_cats(path, ["Pingus"])
    assert [cat["name"] for cat in cats] == ["Golden Cat"]
    assert [problem.split(") ")[1] for problem in problems] == [
        "has the same name as another cat, so it isn't sold", "is missing title, photo, category, price, facts, so it isn't sold",
        "has something the shop doesn't know: prise, so it isn't sold",
        "has a category that isn't one of: video game, exploding, famous, silly, dog, so it isn't sold"]
    path.write_text('{"cats": [,]}')
    cats, problems = load_shop_cats(path)
    assert cats == [] and "line 1" in problems[0]
