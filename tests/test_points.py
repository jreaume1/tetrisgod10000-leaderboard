"""Tests for cat points: selling, the daily streak, the shop and its JSON file."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import FakeInteraction, FakeMember

from tetrisbot.cats import panel_embeds
from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME
from tetrisbot.cats.inventory import CantBuy, Inventory, Wallet
from tetrisbot.cats.points import CATFACT_BONUSES, SELL_VALUE, cat_day, next_bonus, sell_value
from tetrisbot.cats.shop_cats import load_shop_cats
from tetrisbot.cats.tradeup import TRADE_UPS, trade_up_odds
from tetrisbot.commands import shop
from tetrisbot.commands.shop import Shop
from tetrisbot.commands.undosale import UndoSales

TODAY = date(2026, 12, 20)  # the day FakeInteraction happens on
GOLDEN = {"name": "Golden Cat", "title": "Your cat: Golden Cat!", "photo": "golden_cat.jpg", "price": 1000,
          "uses_needed": 3, "facts": ["Shiny."]}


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
    assert inventory.check_in(1, days[-1]) is None  # only the first /catfact of the day counts
    assert inventory.wallet(1, days[-1]) == Wallet(25 * (1 + 2 + 3 + 4 + 5 + 6 + 7 + 7 + 7), 9)
    assert inventory.wallet(1, days[-1] + timedelta(days=2)).streak == 0
    assert inventory.check_in(1, days[-1] + timedelta(days=2)) == 1  # missed a day


def test_days_change_at_midnight_eastern():
    assert cat_day(datetime(2026, 12, 21, 4, 59, tzinfo=timezone.utc)) == TODAY
    assert cat_day(datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)) == TODAY + timedelta(days=1)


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
    assert first.last.content == "<@1> sold 4 cats for 675 points :)" and not first.last.ephemeral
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
    monkeypatch.setattr(panel_embeds, "SHOP_CATS", [cat])
    return tmp_path


async def test_shop_panel(inventory, golden_cat):
    inventory.record(1, "Marketplace Cat", "special")  # so this isn't the first cat they buy
    cog = Shop(inventory, assets_dir=golden_cat)
    i = FakeInteraction()
    await cog.cat_shop.callback(cog, i)
    panel = i.last.view
    panel.selected = CUSTOM_CAT_BY_NAME["Golden Cat"]
    inventory.sell(1, {}, 1500)
    panel.refresh()
    assert panel.buy.disabled  # enough points, but it takes 3 /catfact uses to unlock
    give(inventory, "Bombay", "common", 3)

    first, second = FakeInteraction(), FakeInteraction()
    await panel.buy.callback(first)
    await panel.buy.callback(second)
    assert first.last.how == "followup" and first.last.file.filename == "golden_cat.jpg"
    assert second.last.how == "edit"
    assert inventory.wallet(1, TODAY).points == 500
    assert inventory.find(1, "Golden Cat").tier == "shop"
    assert inventory.catfact_uses(1) == 3  # buying isn't a /catfact use


def test_buying_needs_the_points(inventory):
    inventory.sell(1, {}, 999)
    with pytest.raises(CantBuy):
        inventory.buy(1, "Golden Cat", "shop", 1000)
    assert inventory.wallet(1, TODAY).points == 999 and not inventory.has(1, "Golden Cat")


async def test_point_leaderboard(inventory):
    cog = Shop(inventory)
    i = FakeInteraction()
    await cog.point_leaderboard.callback(cog, i)
    assert i.last.content == "Nobody has any cat points yet. Try /catfact!"
    for user_id in range(1, 13):
        inventory.sell(user_id, {}, 1000 * user_id)
    inventory.buy(12, "Golden Cat", "shop", 12000)  # spent it all, so they're off the board
    await cog.point_leaderboard.callback(cog, i)
    assert i.last.embed.description.startswith("🥇 <@11>: **11,000** points\n🥈 <@10>")
    assert i.last.embed.footer.text == "Page 1 of 2 · You're #11 with 1,000 points"
    assert i.last.allowed_mentions.users is False and not i.last.ephemeral
    await cog.point_leaderboard.callback(cog, i, 3)
    assert (i.last.content, i.last.ephemeral) == ("The cat point leaderboard only has 2 pages.", True)


def test_shop_file_skips_broken_cats(tmp_path):
    path = tmp_path / "shop_cats.json"
    path.write_text(json.dumps({"cats": [
        GOLDEN, {**GOLDEN, "name": "Pingus"}, {"name": "No Price"}, {**GOLDEN, "name": "Typo", "prise": 5}]}))
    cats, problems = load_shop_cats(path, ["Pingus"])
    assert [cat["name"] for cat in cats] == ["Golden Cat"]
    assert [problem.split(") ")[1] for problem in problems] == [
        "has the same name as another cat, so it isn't sold", "is missing title, photo, price, facts, so it isn't sold",
        "has something the shop doesn't know: prise, so it isn't sold"]
    path.write_text('{"cats": [,]}')
    cats, problems = load_shop_cats(path)
    assert cats == [] and "line 1" in problems[0]
