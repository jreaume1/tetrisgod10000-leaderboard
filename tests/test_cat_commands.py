"""Tests for /catfact, /catinventory, /inspectcat and /givecat, and the bot's error replies."""
from datetime import datetime, timezone

import httpx
import pytest
from conftest import FakeInteraction, FakeMember, FakeTextChannel
from discord import app_commands

from tetrisbot.__main__ import main
from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME
from tetrisbot.cats.catapi import CatAPI
from tetrisbot.cats.inventory import Inventory
from tetrisbot.client import TetrisBot
from tetrisbot.commands.cats import Cats
from tetrisbot.config import ASSETS_DIR, GIVE_CAT_ROLES, Secrets

BOMBAY = {"id": "bomb", "name": "Bombay", "description": "A small panther.", "reference_image_id": "5iYq9NmT1"}


def cat_api_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/v1/breeds":
        return httpx.Response(200, json=[BOMBAY])
    if "breed_ids" in request.url.params:
        return httpx.Response(200, json=[{"url": "https://img/bombay-2.jpg"}])
    return httpx.Response(200, json=[{"url": "https://img/bombay.jpg", "breeds": [BOMBAY]}])


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    yield inv
    inv.close()


def make_cats(inventory, handler=cat_api_handler, roll=lambda: None, assets_dir=ASSETS_DIR) -> Cats:
    return Cats(inventory, CatAPI("key", transport=httpx.MockTransport(handler)), assets_dir=assets_dir, roll=roll)


async def run(command, cog, interaction, *args):
    await command.callback(cog, interaction, *args)
    return interaction


# /catfact

async def test_catfact_normal_cat_saved(inventory):
    cats = make_cats(inventory)
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert [s.how for s in i.sent] == ["defer", "edit", "edit", "edit", "edit"]  # 3 frames of the spin, then the cat
    assert i.last.embed.title == "**Your cat: Bombay**"
    assert i.last.embed.footer.text == "You added a new cat to your collection!\n🐱 You now have 1 cat!"
    assert inventory.find(1, "Bombay").count == 1


async def test_catfact_spin_lands_on_the_cat(inventory):
    cats = make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Slungus"])
    i = await run(Cats.catfact, cats, FakeInteraction())
    *_, landed, reveal = i.sent
    assert landed.embed.description.split("\n")[1] == "**▶ 🟣 Slungus ◀**"
    assert reveal.embed.title == "**Your cat: ...wait, that's Slungus!**" and reveal.file.filename == "slungus.jpg"


async def test_catfact_spin_failing_still_shows_the_cat(inventory, monkeypatch):
    from types import SimpleNamespace

    import discord
    i = FakeInteraction()
    real_edit = i.edit_original_response

    async def edit(content=None, *, embed=None, **kwargs):
        if embed.title.startswith("🎰"):
            raise discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "edit failed")
        await real_edit(content, embed=embed, **kwargs)
    i.edit_original_response = edit
    await run(Cats.catfact, make_cats(inventory), i)
    assert i.last.embed.title == "**Your cat: Bombay**"


async def test_catfact_daily_streak(inventory):
    cats = make_cats(inventory)
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.fields[-1].value == "Day 1: **+25 points** to spend in /catshop"
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert "Daily streak" not in str(i.last.embed.to_dict())


async def test_catfact_bonuses(inventory):
    cats = make_cats(inventory)
    for _ in range(24):
        inventory.record(1, "Bombay", "common")
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert (i.last.embed.fields[-1].name, i.last.embed.fields[-1].value) == ("/catfact bonus:", "25 uses: **+100 points**")
    assert inventory.wallet(1, i.created_at.date()).points == 25 + 100  # with the daily streak
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert "bonus" not in str(i.last.embed.to_dict())  # only once

    for _ in range(300):  # someone who was past several before the bonuses existed gets them all at once
        inventory.record(2, "Bombay", "common")
    i = await run(Cats.catfact, cats, FakeInteraction(user=FakeMember(2, "Bob")))
    assert i.last.embed.fields[-1].value.count("uses:") == 4
    assert inventory.wallet(2, i.created_at.date()).points == 25 + 100 + 200 + 500 + 1500


async def test_catfact_climbing_the_leaderboard(inventory):
    inventory.record(2, "Sphynx", "common")
    cats = make_cats(inventory)
    # Alice's first cat puts her on the board below Bob: not a climb
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.footer.text == "You added a new cat to your collection!\n🐱 You now have 1 cat!"
    # A repeat cat doesn't move her
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.footer.text == "You now have 2 of this cat"
    # A new cat takes her past Bob
    cats.roll = lambda: CUSTOM_CAT_BY_NAME["Sonion"]
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.footer.text == (
        "You added a new cat to your collection!\n🐱 You now have 2 cats!\n"
        "📈 You climbed to #1 on the cat leaderboard!")


async def test_catfact_custom_cat(inventory):
    cats = make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Sonion"])
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.description == "🟢 UNCOMMON"
    assert i.last.file.filename == "sonion.jpg"
    assert inventory.find(1, "Sonion").tier == "uncommon"


async def test_catfact_missing_photo_falls_back(inventory, tmp_path):
    cats = make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Pingus"], assets_dir=tmp_path)
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.title == "**Your cat: Bombay**"
    assert not inventory.has(1, "Pingus")


async def test_catfact_api_error_reply(inventory):
    cats = make_cats(inventory, handler=lambda request: httpx.Response(500))
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.how == "followup"
    assert i.last.content.startswith("Sorry, I wasn't able to fetch a cat: ")
    assert i.last.content.endswith(" :(")


@pytest.mark.parametrize("api_status", [200, 500])  # they get the gift even if the normal cat fails
async def test_catfact_christmas_gift_once(inventory, api_status):
    handler = cat_api_handler if api_status == 200 else lambda request: httpx.Response(500)
    cats = make_cats(inventory, handler=handler)
    christmas = datetime(2026, 12, 25, 5, tzinfo=timezone.utc)  # midnight Eastern
    i = await run(Cats.catfact, cats, FakeInteraction(created_at=christmas))
    assert i.sent[0].how == "defer" and i.last.how == "followup"
    assert i.last.content == "🎁 Merry Christmas <@1>! You got a free cat!"
    assert i.last.file.filename == "christmas_pingus.png"
    i = await run(Cats.catfact, cats, FakeInteraction(created_at=christmas))
    assert not any("Merry Christmas" in (s.content or "") for s in i.sent)
    assert inventory.find(1, "Christmas Pingus").count == 1


async def test_catfact_christmas_gift_until_midnight_pacific(inventory):
    moment = datetime(2026, 12, 26, 7, 59, tzinfo=timezone.utc)
    await run(Cats.catfact, make_cats(inventory), FakeInteraction(created_at=moment))
    assert inventory.has(1, "Christmas Pingus")


@pytest.mark.parametrize("moment", [datetime(2026, 12, 25, 4, 59, tzinfo=timezone.utc),
                                    datetime(2026, 12, 26, 8, tzinfo=timezone.utc)])
async def test_catfact_no_gift_outside_christmas(inventory, moment):
    await run(Cats.catfact, make_cats(inventory), FakeInteraction(created_at=moment))
    assert not inventory.has(1, "Christmas Pingus")


async def test_catfact_wrong_channel(inventory):
    i = await run(Cats.catfact, make_cats(inventory), FakeInteraction(channel=FakeTextChannel("general")))
    assert (i.last.content, i.last.ephemeral) == ("Please use this command in the #cat-fact text channel.", True)


# /catinventory

async def test_inventory_empty_and_full(inventory, sample_cats):
    cats = make_cats(inventory)
    i = await run(Cats.inventory, cats, FakeInteraction(), None)
    assert i.last.content == "Alice hasn't found any cats yet. Try /catfact!"
    inventory.record(1, "Pingus", "legendary")
    bob = FakeMember(2, "Bob")
    i = await run(Cats.inventory, cats, FakeInteraction(user=bob), FakeMember(1, "Alice"))
    assert i.last.embed.title == "Alice's cats"
    assert i.last.embed.description == "Famous cats found: **1/12**"


# /inspectcat

async def test_inspectcat_custom_and_breed_and_not_owned(inventory):
    cats = make_cats(inventory)
    inventory.record(1, "Beta Cat", "special")
    inventory.record(1, "Bombay", "common")
    inventory.record(1, "Bombay", "common")

    i = await run(Cats.inspect_cat, cats, FakeInteraction(), "Beta Cat")
    assert i.last.file.filename == "beta_cat.gif"
    assert i.last.embed.fields[-1].name == "Your collection:"

    i = await run(Cats.inspect_cat, cats, FakeInteraction(), "Bombay")
    assert [s.how for s in i.sent] == ["defer", "followup"]
    assert i.last.embed.image.url == "https://img/bombay-2.jpg"
    assert i.last.embed.fields[-1].value.startswith("You have 2, first found on <t:")

    i = await run(Cats.inspect_cat, cats, FakeInteraction(), "Slungus")
    assert (i.last.content, i.last.ephemeral) == ("You haven't found Slungus yet. Try /catfact!", True)


async def test_inspectcat_missing_photo(inventory, tmp_path):
    inventory.record(1, "Pingus", "legendary")
    i = await run(Cats.inspect_cat, make_cats(inventory, assets_dir=tmp_path), FakeInteraction(), "Pingus")
    assert (i.last.content, i.last.ephemeral) == ("Pingus's picture is missing right now. Sorry!", True)


async def test_inspectcat_breed_picture_unavailable(inventory):
    inventory.record(1, "Bombay", "common")
    cats = make_cats(inventory, handler=lambda request: httpx.Response(503))
    i = await run(Cats.inspect_cat, cats, FakeInteraction(), "Bombay")
    assert i.last.embed.fields[0].value == "Couldn't get a picture of this breed right now."


async def test_autocomplete_max_25(inventory):
    for n in range(40):
        inventory.record(1, f"Breed {n:02d}", "common")
    cats = make_cats(inventory)
    assert len(await Cats.inspect_cat_autocomplete(cats, FakeInteraction(), "")) == 25
    assert [c.value for c in await Cats.inspect_cat_autocomplete(cats, FakeInteraction(), "breed 3")] == [
        f"Breed {n}" for n in range(30, 40)]


# /givecat

async def test_givecat_once_then_already(inventory):
    cats = make_cats(inventory)
    alice = FakeMember(1, "Alice")
    choice = app_commands.Choice(name="Beta Cat", value="Beta Cat")
    i = await run(Cats.give_cat, cats, FakeInteraction(user=FakeMember(9, "Admin", admin=True)), alice, choice)
    assert i.last.content == "🎁 <@1> received a special cat!"
    assert i.last.embed.footer.text == "Thank you for beta testing! 💖"
    i = await run(Cats.give_cat, cats, FakeInteraction(), alice, choice)
    assert (i.last.content, i.last.ephemeral) == ("Alice already has Beta Cat.", True)


@pytest.mark.parametrize("roles, admin, allowed", [
    *[((role_id,), False, True) for role_id in GIVE_CAT_ROLES.values()],
    ((), True, True),
    ((1529539602703056906,), False, False),  # Trusted Adult only
    ((), False, False),
])
def test_givecat_role_check(roles, admin, allowed):
    from tetrisbot.checks import can_give_cats
    assert can_give_cats(FakeInteraction(user=FakeMember(5, "Someone", roles, admin))) is allowed


def test_givecat_hidden_by_default():
    command = Cats.give_cat
    assert command.default_permissions.administrator
    assert [c.name for c in command.parameters[1].choices] == [
        "Beta Cat", "Christmas Pingus", "Auction Cat", "Seller Cat", "Marketplace Cat", "Trader Cat"]


# Error replies

@pytest.fixture
def bot(inventory):
    return TetrisBot(Secrets("token", "key"), inventory=inventory,
                     cat_api=CatAPI("key", transport=httpx.MockTransport(cat_api_handler)))


async def test_cooldown_reply_text(bot):
    i = FakeInteraction(command=Cats.catfact)
    await bot.on_app_command_error(i, app_commands.CommandOnCooldown(app_commands.Cooldown(1, 60), 41.6))
    assert (i.last.content, i.last.ephemeral) == ("⏳ Slow down! You can use /catfact again in 42 seconds.", True)


async def test_inventory_and_catalog_have_a_30_second_cooldown():
    from datetime import timedelta
    for user_id, command in enumerate((Cats.inventory, Cats.catalog), start=9001):  # ids no other test uses
        cooldown_check = command.checks[0]
        first = FakeInteraction(user=FakeMember(user_id))
        assert await cooldown_check(first)
        with pytest.raises(app_commands.CommandOnCooldown) as refused:
            await cooldown_check(FakeInteraction(user=FakeMember(user_id), created_at=first.created_at))
        assert refused.value.cooldown.per == 30
        assert await cooldown_check(FakeInteraction(user=FakeMember(user_id + 100), created_at=first.created_at))
        assert await cooldown_check(FakeInteraction(user=FakeMember(user_id),
                                                    created_at=first.created_at + timedelta(seconds=31)))


async def test_givecat_refusal_text(bot):
    i = FakeInteraction(command=Cats.give_cat)
    await bot.on_app_command_error(i, app_commands.CheckFailure())
    assert i.last.content == "🚫 Only the Pingus, Pingus HR, HR Department and Developer roles can give away cats."
    assert i.last.ephemeral


def test_no_message_content_intent(bot):
    assert not bot.intents.message_content


# Check mode

def test_check_mode_lists_all_commands(capsys):
    main(["--check"])
    out = capsys.readouterr().out
    assert out.strip().endswith(
        "Commands: /getstats, /ily, /undress, /catfact, /catinventory, /inspectcat, /catalog, /catleaderboard, /givecat, /cattradeup, /sellcats, /catshop, /catpointleaderboard, /cattrade, /catauction, /catauctionhouse, /undosale")


def test_check_mode_fails_on_missing_photo(capsys, monkeypatch, tmp_path):
    import tetrisbot.__main__ as entry
    monkeypatch.setattr(entry, "ASSETS_DIR", tmp_path)
    with pytest.raises(SystemExit) as exit_info:
        main(["--check"])
    assert exit_info.value.code == 1
    assert "Warning: Pingus uses assets/pingus.jpg, which doesn't exist" in capsys.readouterr().out


async def test_inspectcat_uses_saved_tier_for_removed_custom_cat(inventory):
    inventory.record(1, "Retired Cat", "rare")  # a custom cat that was later removed from CUSTOM_CATS
    i = await run(Cats.inspect_cat, make_cats(inventory), FakeInteraction(), "Retired Cat")
    assert i.last.embed.description == "🔵 RARE"


async def test_setup_hook_survives_sync_failure(bot, monkeypatch):
    from types import SimpleNamespace

    import discord

    async def failing_sync(*args, **kwargs):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "sync failed")
    monkeypatch.setattr(bot.tree, "sync", failing_sync)
    await bot.setup_hook()  # must not raise: the bot keeps running with the commands Discord already has
    assert len(bot.tree.get_commands()) == 17


async def test_startup_warns_about_missing_photos(bot, monkeypatch, tmp_path, caplog):
    import tetrisbot.client as client

    async def no_sync(*args, **kwargs):
        return []
    monkeypatch.setattr(bot.tree, "sync", no_sync)
    monkeypatch.setattr(client, "ASSETS_DIR", tmp_path)
    await bot.setup_hook()
    assert ("Pingus has no photo at assets/pingus.jpg; "
            "/catfact will show a normal cat instead if it's rolled") in caplog.text


async def test_restart_alerts(bot, monkeypatch, caplog):
    from types import SimpleNamespace

    async def no_sync(*args, **kwargs):
        return []
    monkeypatch.setattr(bot.tree, "sync", no_sync)
    monkeypatch.setattr(type(bot), "user", SimpleNamespace(id=1), raising=False)
    await bot.setup_hook()
    await bot.on_ready()
    await bot.on_ready()  # Discord gave the bot a new session
    await bot.close()
    await bot.close()  # closing twice alerts once
    alerts = [r.getMessage() for r in caplog.records if getattr(r, "alert", False)]
    assert alerts == ["🔄 Tetrisbot10000 is starting up", "✅ Tetrisbot10000 is connected and ready",
                      "🔌 Tetrisbot10000 reconnected to Discord with a new session",
                      "🛑 Tetrisbot10000 is shutting down"]


async def test_inspectcat_unknown_name(inventory):
    i = await run(Cats.inspect_cat, make_cats(inventory), FakeInteraction(), "Fluffernutter")
    assert (i.last.content, i.last.ephemeral) == ("Fluffernutter doesn't exist. Pick a cat from the list!", True)


async def test_inspectcat_real_cats_not_caught(inventory):
    cats = make_cats(inventory)
    for name in ["Bombay", "Slungus", "Beta Cat"]:  # a breed, a custom cat, a special cat
        i = await run(Cats.inspect_cat, cats, FakeInteraction(), name)
        assert i.last.content == f"You haven't found {name} yet. Try /catfact!"


async def test_inspectcat_ignores_capitals(inventory):
    inventory.record(1, "Pingus", "legendary")
    i = await run(Cats.inspect_cat, make_cats(inventory), FakeInteraction(), "pingus")
    assert i.last.file.filename == "pingus.jpg"
    i = await run(Cats.inspect_cat, make_cats(inventory), FakeInteraction(), "bombay")
    assert i.last.content == "You haven't found Bombay yet. Try /catfact!"


async def test_inspectcat_unknown_name_when_catapi_down(inventory):
    cats = make_cats(inventory, handler=lambda request: httpx.Response(503))
    i = await run(Cats.inspect_cat, cats, FakeInteraction(), "Fluffernutter")
    # Can't tell whether it's a real breed, so don't claim it doesn't exist
    assert i.last.content == "You haven't found Fluffernutter yet. Try /catfact!"


async def test_inspectcat_slow_catapi_still_replies(inventory, monkeypatch):
    import asyncio

    import tetrisbot.commands.cats as cats_module

    async def slow(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=[BOMBAY])
    monkeypatch.setattr(cats_module, "BREED_LOOKUP_TIMEOUT", 0.05)
    i = await run(Cats.inspect_cat, make_cats(inventory, handler=slow), FakeInteraction(), "Fluffernutter")
    assert i.last.content == "You haven't found Fluffernutter yet. Try /catfact!"


async def test_catalog_only_missing(inventory):
    cats = make_cats(inventory)  # TheCatAPI's fake breed list is just Bombay
    inventory.record(1, "Bombay", "common")
    i = await run(Cats.catalog, cats, FakeInteraction(), None, True)
    assert [s.how for s in i.sent] == ["defer", "followup"]
    assert i.last.embed.title == "Alice's missing cats"
    assert "⚪ COMMON" not in [f.name for f in i.last.embed.fields]  # every breed caught


async def test_catalog_shows_every_cat(inventory):
    inventory.record(1, "Bombay", "common")
    i = await run(Cats.catalog, make_cats(inventory), FakeInteraction(), None)
    assert [s.how for s in i.sent] == ["defer", "followup"]
    assert i.last.embed.title == "Alice's cat catalog"
    assert {f.name: f.value for f in i.last.embed.fields}["⚪ COMMON (1/1)"] == "✅ Bombay"


async def test_catalog_only_missing_everything_caught(inventory):
    from tetrisbot.cats.rolls import ROLLABLE_NAMES
    for name in ROLLABLE_NAMES:
        inventory.record(1, name, "rare")
    inventory.record(1, "Bombay", "common")
    i = await run(Cats.catalog, make_cats(inventory), FakeInteraction(), None, True)
    assert i.last.content == "Alice has found every cat! 🎉"


async def test_catalog_other_user_and_wrong_channel(inventory):
    cats = make_cats(inventory)
    i = await run(Cats.catalog, cats, FakeInteraction(), FakeMember(2, "Bob"))
    assert i.last.embed.title == "Bob's cat catalog"
    i = await run(Cats.catalog, cats, FakeInteraction(channel=FakeTextChannel("general")), None)
    assert (i.last.content, i.last.ephemeral) == ("Please use this command in the #cat-fact text channel.", True)


async def test_catleaderboard_command(inventory):
    cats = make_cats(inventory)
    i = await run(Cats.leaderboard, cats, FakeInteraction())
    assert i.last.content == "Nobody has found any cats yet. Try /catfact!"
    inventory.record(2, "Bombay", "common")
    i = await run(Cats.leaderboard, cats, FakeInteraction())
    assert i.last.embed.description.startswith("🥇 <@2>")
    assert i.last.allowed_mentions.users is False  # names show, but nobody gets pinged
    i = await run(Cats.leaderboard, cats, FakeInteraction(channel=FakeTextChannel("general")))
    assert i.last.ephemeral


async def test_catleaderboard_pages(inventory):
    for user_id in range(1, 13):
        inventory.record(user_id, "Bombay", "common")
    cats = make_cats(inventory)
    i = await run(Cats.leaderboard, cats, FakeInteraction(), 2)
    assert i.last.embed.description.split("\n")[0].startswith("11. <@11>")
    assert i.last.embed.footer.text == "Page 2 of 2 · You're #1 with 1 cat"
    i = await run(Cats.leaderboard, cats, FakeInteraction(), 3)
    assert (i.last.content, i.last.ephemeral) == ("The cat leaderboard only has 2 pages.", True)
