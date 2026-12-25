"""Tests for /cattrade: swapping cats safely, and the trade window."""
import pytest
from conftest import FakeInteraction, FakeMember

from tetrisbot.cats import trade as trade_rules
from tetrisbot.cats.inventory import Inventory, MissingCat
from tetrisbot.commands.trade import Trades

ALICE, BOB = FakeMember(1, "Alice"), FakeMember(2, "Bob")


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    for user_id, name, tier, count in [(1, "Shrimp", "rare", 3), (2, "Slungus", "epic", 1), (1, "Beta Cat", "special", 1),
                                       (1, "Trader Cat", "special", 1), (2, "Trader Cat", "special", 1)]:
        for _ in range(count):
            inv.record(user_id, name, tier)
    yield inv
    inv.close()


def test_trade_is_all_or_nothing(inventory):
    with pytest.raises(MissingCat) as error:
        inventory.trade(1, {"Shrimp": 2}, 2, {"Slungus": 2})  # Bob only has one
    assert error.value.user_id == 2
    assert inventory.find(1, "Shrimp").count == 3 and not inventory.has(2, "Shrimp")

    inventory.trade(1, {"Shrimp": 2}, 2, {"Slungus": 1})
    assert inventory.find(1, "Shrimp").count == 1 and inventory.find(2, "Shrimp").count == 2
    assert inventory.find(1, "Slungus").tier == "epic" and not inventory.has(2, "Slungus")
    assert inventory.catfact_uses(1) == 3 and inventory.catfact_uses(2) == 1  # trading isn't a /catfact use


async def open_trade(inventory):
    i = FakeInteraction(user=ALICE)
    await Trades.cat_trade.callback(Trades(inventory), i, BOB)
    return i.last.view, i.channel


async def put_in(window, player, tier, name):
    i = FakeInteraction(user=player)
    await window.change.callback(i)
    panel = i.last.view
    assert i.last.ephemeral
    panel.tier = tier
    panel.pick([name])
    await panel.show(FakeInteraction(user=player))
    return panel


async def click(button, player):
    i = FakeInteraction(user=player)
    await button.callback(i)
    return i.last


async def test_trade_window(inventory, monkeypatch):
    monkeypatch.setattr(trade_rules, "LOOK_AGAIN_SECONDS", 0)
    window, channel = await open_trade(inventory)
    assert window.ready.disabled
    panel = await put_in(window, ALICE, "rare", "Shrimp")
    await click(panel.one_more, ALICE)
    await put_in(window, BOB, "epic", "Slungus")
    assert window.trade.offers == {1: {"Shrimp": 2}, 2: {"Slungus": 1}}
    assert channel.edits[-1].fields[1].value == "🟣 Slungus ×1 ⚠️ last one"

    await click(window.ready, ALICE)
    await click(window.ready, BOB)
    await click(window.confirm, BOB)
    await click(panel.one_less, ALICE)  # Alice sneaks one out after Bob confirmed: everyone has to agree again
    assert not window.trade.ready and not window.trade.confirmed and window.confirm.disabled
    await click(window.confirm, ALICE)
    assert not inventory.has(2, "Shrimp")

    for button in (window.ready, window.confirm):
        await click(button, ALICE)
        last = await click(button, BOB)
    assert last.embed.title == "🤝 Trade complete!" and last.view is None
    assert inventory.find(1, "Shrimp").count == 2 and inventory.find(2, "Shrimp").count == 1
    assert inventory.has(1, "Slungus") and not inventory.has(2, "Slungus")
    await click(panel.one_more, ALICE)  # the old private panel can't change a finished trade
    assert window.trade.offers[1] == {"Shrimp": 1}


async def test_ready_waits_after_the_other_player_changes_something(inventory):
    window, _ = await open_trade(inventory)
    await put_in(window, ALICE, "rare", "Shrimp")
    assert (await click(window.ready, BOB)).ephemeral and not window.trade.ready
    await click(window.ready, ALICE)  # her own change doesn't hold her up
    assert window.trade.ready == {1}


async def test_cat_sold_while_the_trade_is_open(inventory, monkeypatch):
    monkeypatch.setattr(trade_rules, "LOOK_AGAIN_SECONDS", 0)
    window, _ = await open_trade(inventory)
    panel = await put_in(window, ALICE, "rare", "Shrimp")
    await click(panel.all_of_them, ALICE)
    for button in (window.ready, window.confirm):
        await click(button, ALICE)
        if button is window.confirm:
            inventory.sell(1, {"Shrimp": 1}, 300)
        last = await click(button, BOB)
    assert "nothing was traded" in last.embed.description
    assert window.trade.offers[1] == {"Shrimp": 2} and not inventory.has(2, "Shrimp")


async def test_only_changing_cats_resets_ready_and_confirm(inventory, monkeypatch):
    """Coming back to Discord and clicking around, or pressing a button again, must not undo what they agreed to."""
    monkeypatch.setattr(trade_rules, "LOOK_AGAIN_SECONDS", 0)
    window, channel = await open_trade(inventory)
    panel = await put_in(window, ALICE, "rare", "Shrimp")
    for player in (ALICE, BOB):
        await click(window.ready, player)
    await click(window.confirm, ALICE)

    await click(panel.tier_buttons[0], ALICE)  # another tier's tab
    await click(panel.next_page, ALICE)
    await click(window.change, ALICE)  # opening the private panel again
    panel.pick(["Shrimp"])  # a cat that's already in
    await panel.show(FakeInteraction(user=ALICE))
    await panel.on_timeout()
    await click(window.confirm, ALICE)
    assert window.trade.ready == {1, 2} and window.trade.confirmed == {1}
    await click(window.ready, ALICE)
    await click(window.ready, BOB)
    assert window.trade.ready == {1, 2} and window.trade.confirmed == {1}

    await click(panel.one_more, ALICE)
    assert not window.trade.ready and not window.trade.confirmed
    assert channel.edits[-1].description.startswith("⚠️ Alice changed their cats")
    assert "⚠️" not in (await click(window.ready, BOB)).embed.description


async def test_taking_a_cat_out(inventory):
    window, channel = await open_trade(inventory)
    panel = await put_in(window, ALICE, "rare", "Shrimp")
    await click(panel.all_of_them, ALICE)
    await click(window.ready, ALICE)
    assert [option.label for option in panel.take_out_picker.options] == ["Shrimp"]
    panel.take_out_cat("Shrimp")
    i = FakeInteraction(user=ALICE)
    await panel.show(i)
    assert window.trade.empty and not window.trade.ready
    assert i.last.embed.description.startswith("Took out Shrimp ×3.")
    assert channel.edits[-1].fields[0].value == "Nothing"
    assert panel.take_out_picker not in panel.children  # nothing left to take out
    await click(panel.one_more, ALICE)
    assert window.trade.offers[1] == {"Shrimp": 1}


async def test_special_cats_cannot_be_put_in(inventory):
    window, _ = await open_trade(inventory)
    await put_in(window, ALICE, "special", "Beta Cat")
    assert window.trade.empty


async def test_only_the_two_players_can_use_the_window(inventory):
    window, _ = await open_trade(inventory)
    stranger = FakeInteraction(user=FakeMember(3, "Carl"))
    assert not await window.interaction_check(stranger) and stranger.last.ephemeral


async def test_no_trading_with_yourself(inventory):
    i = FakeInteraction(user=ALICE)
    await Trades.cat_trade.callback(Trades(inventory), i, ALICE)
    assert i.last.view is None
