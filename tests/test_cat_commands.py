"""Tests for /catfact, /catinventory, /inspectcat and /givecat, and the bot's error replies."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from conftest import FakeInteraction, FakeMember, FakeTextChannel
from discord import app_commands

from tetrisbot.__main__ import main
from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME
from tetrisbot.cats.catapi import CatAPI
from tetrisbot.cats.inventory import Inventory
from tetrisbot.cats.points import CATFACT_COST, CATFACT_POINTS
from tetrisbot.client import TetrisBot
from tetrisbot.commands.cats import Cats, catfact_cooldown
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
    for user_id in (1, 2):
        inv.give_points(user_id, 100)  # to pay for /catfact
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


async def test_legendary_cats_unlock_after_50_catfacts(inventory):
    cats = make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Pingus"])
    for _ in range(49):
        inventory.record(1, "Bombay", "common")
    unlocked = "🔓 Legendary cats unlocked!"
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.title == "**Your cat: Bombay**" and unlocked in [field.name for field in i.last.embed.fields]
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert inventory.has(1, "Pingus") and unlocked not in [field.name for field in i.last.embed.fields]


async def test_catfact_spin_lands_on_the_cat(inventory):
    cats = make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Slungus"])
    i = await run(Cats.catfact, cats, FakeInteraction())
    *_, landed, reveal = i.sent
    assert landed.embed.description.split("\n")[1] == "**🟣 Slungus** ◀"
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


async def test_catfact_costs_points(inventory):
    broke = FakeInteraction(user=FakeMember(3, "Carol"), client=SimpleNamespace(inventory=inventory))
    inventory.give_points(3, CATFACT_COST - 1)
    assert catfact_cooldown(broke) is None  # being turned away doesn't start the wait
    i = await run(Cats.catfact, make_cats(inventory), broke)
    assert i.last.ephemeral and i.last.content.startswith("🚫 /catfact costs **25** points and you have **24**.")
    assert inventory.catfact_uses(3) == 0 and inventory.wallet(3, i.created_at.date()).points == 24
    inventory.give_points(3, 1)
    assert catfact_cooldown(broke).per == 90
    i = await run(Cats.catfact, make_cats(inventory), broke)
    assert inventory.catfact_uses(3) == 1 and inventory.wallet(3, i.created_at.date()).streak == 0


async def test_catfact_price_doubles_after_every_20_in_a_day(inventory, monkeypatch):
    monkeypatch.setitem(CATFACT_POINTS, "common", (0, 0))  # so only the price changes their points
    monkeypatch.setattr("tetrisbot.cats.inventory.CATFACT_BONUSES", {})
    cats = make_cats(inventory)
    inventory.give_points(1, 5000)

    async def price(**when):
        before = inventory.wallet(1, date(2026, 12, 20)).points
        await run(Cats.catfact, cats, FakeInteraction(**when))
        return before - inventory.wallet(1, date(2026, 12, 20)).points

    assert [await price() for _ in range(41)] == [25] * 20 + [50] * 20 + [100]
    assert await price(created_at=datetime(2026, 12, 21, tzinfo=timezone.utc)) == 25  # it starts over at midnight UTC


async def test_catfact_says_when_the_price_goes_up(inventory, monkeypatch):
    monkeypatch.setitem(CATFACT_POINTS, "common", (0, 0))
    cats = make_cats(inventory)
    inventory.give_points(1, 20 * 25 + 49 - 100)  # enough for 20, and then 1 point short of the next one
    for _ in range(19):
        i = await run(Cats.catfact, cats, FakeInteraction())
    assert "💸" not in str(i.last.embed.to_dict())
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert (i.last.embed.fields[-1].name, i.last.embed.fields[-1].value) == (
        "💸 That's 20 /catfacts today!",
        "The next ones cost **50 points** each. It's back to 25 in **24 hours** (at <t:1797811200:t>).")
    i = await run(Cats.catfact, cats, FakeInteraction(client=SimpleNamespace(inventory=inventory)))
    assert i.last.ephemeral and i.last.content == (
        "🚫 /catfact costs **50** points and you have **49**. Get more with /meow, /dailycatpoints or /sellcats, "
        "or wait until it's back to 25 in **24 hours** (at <t:1797811200:t>).")
    assert catfact_cooldown(i) is None  # being turned away doesn't start the wait at the higher price either


async def test_catfact_api_error_gives_back_the_higher_price(inventory):
    inventory.give_points(1, 5000)
    for _ in range(20):
        await run(Cats.catfact, make_cats(inventory), FakeInteraction())
    points = inventory.wallet(1, date(2026, 12, 20)).points
    broken = make_cats(inventory, handler=lambda request: httpx.Response(500))
    for _ in range(21):  # none of these count, so the price doesn't go up again
        i = await run(Cats.catfact, broken, FakeInteraction())
        assert i.last.content.endswith(" :( You got your 50 points back.")
    assert inventory.wallet(1, date(2026, 12, 20)).points == points


async def test_catfact_bonuses(inventory, monkeypatch):
    monkeypatch.setitem(CATFACT_POINTS, "common", (7, 7))
    cats = make_cats(inventory)
    for _ in range(24):
        inventory.record(1, "Bombay", "common")
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert (i.last.embed.fields[-1].name, i.last.embed.fields[-1].value) == ("/catfact bonus:", "25 uses: **+100 points**")
    assert i.last.embed.fields[-2].value == "**+7 points** · Total: **182**"  # the total counts the bonus
    assert inventory.wallet(1, i.created_at.date()).points == 100 - 25 + 100 + 7
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.fields[-1].value == "**+7 points** · Total: **164**"  # every use gives these
    assert "bonus" not in str(i.last.embed.to_dict())  # only once

    for _ in range(300):  # someone who was past several before the bonuses existed gets them all at once
        inventory.record(2, "Bombay", "common")
    i = await run(Cats.catfact, cats, FakeInteraction(user=FakeMember(2, "Bob")))
    assert i.last.embed.fields[-1].value.count("uses:") == 4
    assert inventory.wallet(2, i.created_at.date()).points == 100 - 25 + 100 + 200 + 500 + 1500 + 7


async def test_catfact_gives_more_points_for_rarer_tiers(inventory, monkeypatch):
    tiers = ["common", "uncommon", "rare", "epic", "legendary"]
    assert list(CATFACT_POINTS) == tiers
    ends = [end for tier in tiers for end in CATFACT_POINTS[tier]]
    assert ends == sorted(set(ends))  # a rarer tier's lowest always beats the last tier's highest
    monkeypatch.setitem(CATFACT_POINTS, "epic", (1250, 1250))
    i = await run(Cats.catfact, make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Slungus"]),
                  FakeInteraction())
    assert "**+1,250 points** · Total: **1,325**" in [field.value for field in i.last.embed.fields]
    assert inventory.wallet(1, i.created_at.date()).points == 100 - 25 + 1250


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
    cats = make_cats(inventory, roll=lambda: CUSTOM_CAT_BY_NAME["Slungus"], assets_dir=tmp_path)
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.embed.title == "**Your cat: Bombay**"
    assert not inventory.has(1, "Slungus")


async def test_catfact_api_error_reply(inventory):
    cats = make_cats(inventory, handler=lambda request: httpx.Response(500))
    i = await run(Cats.catfact, cats, FakeInteraction())
    assert i.last.how == "followup"
    assert i.last.content.startswith("Sorry, I wasn't able to fetch a cat: ")
    assert i.last.content.endswith(" :( You got your 25 points back.")
    assert inventory.wallet(1, i.created_at.date()).points == 100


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
    async def no_commands(*args, **kwargs):
        return []
    bot = TetrisBot(Secrets("token", "key"), inventory=inventory,
                    cat_api=CatAPI("key", transport=httpx.MockTransport(cat_api_handler)))
    bot.http.get_global_commands = no_commands
    return bot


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
        "Commands: /getstats, /ily, /undress, /catfact, /catinventory, /inspectcat, /catalog, /catleaderboard, /givecat, /cattradeup, /sellcats, /catshop, /catpoints, /dailycatpoints, /meow, /catpointleaderboard, /givecatpoints, /cattrade, /catauction, /catauctionhouse, /undosale, /undopurchase")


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
    assert len(bot.tree.get_commands()) == 22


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


@pytest.mark.parametrize(("versions", "outdated"), [
    ({"meow": "2"}, True),
    ({}, True),  # /meow is gone, but people's apps still show it
    ({"meow": "1", "new": "2"}, False),
])
async def test_refresh_tip_after_a_command_changes(bot, monkeypatch, versions, outdated):
    from types import SimpleNamespace

    from conftest import FakeTextChannel

    from tetrisbot.client import OUTDATED_TIP
    me = SimpleNamespace(id=1)
    registered = {"meow": "1"}

    class Channel(FakeTextChannel):
        def __init__(self, name, *texts):
            super().__init__(name)
            self.posts = [self.post(text) for text in texts]

        def post(self, text):
            async def delete():
                self.posts = [other for other in self.posts if other is not post]
            post = SimpleNamespace(content=text, author=me, delete=delete)
            return post

        async def send(self, text):
            self.posts.append(self.post(text))

        async def history(self, limit):
            for post in reversed(self.posts):
                yield post

    async def get_commands(*args):
        return [{"name": name, "version": version} for name, version in registered.items()]

    async def sync(*args, **kwargs):
        nonlocal registered
        registered = versions
    monkeypatch.setattr(bot.http, "get_global_commands", get_commands)
    monkeypatch.setattr(bot.tree, "sync", sync)
    monkeypatch.setattr(type(bot), "user", me, raising=False)
    cat_fact, bot_test = Channel("cat-fact", OUTDATED_TIP, "a cat"), Channel("bot-test")
    monkeypatch.setattr(bot, "get_all_channels", lambda: [cat_fact, bot_test])
    await bot.setup_hook()
    await bot.on_ready()
    # The new tip replaces the last one, so there's never more than one
    assert [post.content for post in cat_fact.posts] == (["a cat", OUTDATED_TIP] if outdated else [OUTDATED_TIP, "a cat"])
    assert not bot_test.posts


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
    i = await run(Cats.catalog, cats, FakeInteraction(), True)
    assert [s.how for s in i.sent] == ["defer", "followup"]
    assert i.last.embed.title == "Alice's missing cats"
    assert "⚪ COMMON" not in [f.name for f in i.last.embed.fields]  # every breed caught


async def test_catalog_shows_every_cat(inventory):
    inventory.record(1, "Bombay", "common")
    i = await run(Cats.catalog, make_cats(inventory), FakeInteraction(), False)
    assert [s.how for s in i.sent] == ["defer", "followup"]
    assert i.last.embed.title == "Alice's cat catalog"
    assert {f.name: f.value for f in i.last.embed.fields}["⚪ COMMON (1/1)"] == "✅ Bombay"


async def test_catalog_only_missing_everything_caught(inventory):
    from tetrisbot.cats.rolls import ROLLABLE_NAMES
    for name in ROLLABLE_NAMES:
        inventory.record(1, name, "rare")
    inventory.record(1, "Bombay", "common")
    i = await run(Cats.catalog, make_cats(inventory), FakeInteraction(), True)
    assert i.last.content == "Alice has found every cat! 🎉"


async def test_catalog_other_user_and_wrong_channel(inventory):
    cats = make_cats(inventory)
    i = await run(Cats.catalog, cats, FakeInteraction(), False, FakeMember(2, "Bob"))
    assert i.last.embed.title == "Bob's cat catalog"
    i = await run(Cats.catalog, cats, FakeInteraction(channel=FakeTextChannel("general")), False)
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


async def test_hidden_cats_in_someone_elses_collection(inventory, sample_cats):
    """Looking at someone else's cats doesn't give away hidden cats the viewer hasn't found."""
    cats, bob = make_cats(inventory), FakeMember(2, "Bob")
    for name in ("Slungus", "Pibble"):
        inventory.record(2, name, "epic")

    async def epics() -> list[str]:
        shown = [await run(Cats.inventory, cats, FakeInteraction(), bob), await run(Cats.catalog, cats, FakeInteraction(), False, bob)]
        return [field.value for i in shown for field in i.last.embed.fields if field.name.startswith("🟣 EPIC")]

    in_inventory, in_catalog = await epics()
    assert in_inventory == "Pibble ×1\n??? ×1"  # last, so its place doesn't give it away
    assert in_catalog.split("\n")[-1] == "✅ ???" and "Slungus" not in in_catalog
    inventory.record(1, "Slungus", "epic")  # now the viewer has found it too
    assert all("Slungus" in text and "???" not in text for text in await epics())
    # Someone who has it sees its name even where the other player is missing it
    i = await run(Cats.catalog, cats, FakeInteraction(), True, FakeMember(3, "Carol"))
    assert "Slungus" in "\n".join(field.value for field in i.last.embed.fields)
