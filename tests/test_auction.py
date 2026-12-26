"""Tests for /catauction: bidding, holding cats and points, and the auction message."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest
from conftest import FakeInteraction, FakeMember

from tetrisbot.cats.inventory import AlreadyAuctioning, CantBid, Inventory, MissingCat
from tetrisbot.commands.auction import AuctionButton, Auctions

ALICE, BOB, CARL = FakeMember(1, "Alice"), FakeMember(2, "Bob"), FakeMember(3, "Carl")
NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    for name, tier in [("Shrimp", "rare"), ("Bombay", "common"), ("Bombay", "common"), ("Beta Cat", "special")]:
        inv.record(1, name, tier)
    for user_id in (1, 2, 3):
        inv.record(user_id, "Auction Cat", "special")  # so starting or bidding doesn't also give them one
        inv.sell(user_id, {}, 1000)
    yield inv
    inv.close()


def points(inventory):
    return [inventory.wallet(user_id, NOW.date()).points for user_id in (1, 2, 3)]


def start(inventory, name="Shrimp", amount=1, start_bid=300, minutes=5):
    return inventory.start_auction(1, "Alice", name, amount, start_bid, NOW + timedelta(minutes=minutes), 5, NOW)


def test_bidding_holds_points_and_the_best_bid_wins(inventory):
    auction = start(inventory)
    assert not inventory.has(1, "Shrimp")
    with pytest.raises(AlreadyAuctioning):
        start(inventory, "Bombay")
    assert inventory.bid(auction.id, 2, "Bob", 300, NOW).next_bid == 315
    assert points(inventory) == [1000, 700, 1000]
    for bidder, amount in [(1, 500), (2, 500), (3, 314), (3, 1001)]:  # the seller, the top bidder, too low, too poor
        with pytest.raises(CantBid):
            inventory.bid(auction.id, bidder, "x", amount, NOW)
    inventory.bid(auction.id, 3, "Carl", 315, NOW)
    assert points(inventory) == [1000, 1000, 685]
    inventory.finish_auction(auction.id)
    assert inventory.finish_auction(auction.id) is None  # it only pays out once
    assert points(inventory) == [1315, 1000, 685]
    assert inventory.find(3, "Shrimp")[:2] == ("rare", 1) and not inventory.has(1, "Shrimp")


def test_no_bids_gives_the_cats_back_as_they_were(inventory):
    before = inventory.find(1, "Bombay")
    with pytest.raises(MissingCat):
        start(inventory, "Bombay", 3)
    inventory.finish_auction(start(inventory, "Bombay", 2).id)
    assert inventory.find(1, "Bombay") == before


def test_a_late_bid_resets_the_clock(inventory):
    auction = start(inventory)
    late = auction.ends_at - timedelta(seconds=10)
    assert inventory.bid(auction.id, 2, "Bob", 300, NOW).ends_at == auction.ends_at
    ends_at = inventory.bid(auction.id, 3, "Carl", 400, late).ends_at
    assert ends_at == late + timedelta(seconds=30)
    with pytest.raises(CantBid):
        inventory.bid(auction.id, 2, "Bob", 900, ends_at)
    assert not inventory.due_auctions(auction.ends_at) and len(inventory.due_auctions(ends_at)) == 1


def test_a_long_auction_ends_after_a_day_without_bids(inventory):
    day = timedelta(hours=24)
    auction = start(inventory, minutes=60 * 24 * 365)
    assert auction.closes_at == NOW + day  # nobody ever bid
    auction = inventory.bid(auction.id, 2, "Bob", 300, NOW + timedelta(hours=23))
    assert auction.closes_at == NOW + timedelta(hours=23) + day
    assert not inventory.due_auctions(NOW + day) and len(inventory.due_auctions(auction.closes_at)) == 1
    with pytest.raises(CantBid):
        inventory.bid(auction.id, 3, "Carl", 900, auction.closes_at)


def test_opening_a_database_from_the_first_version(tmp_path):
    old = Inventory(tmp_path / "cats.db")
    old.record(1, "Shrimp", "rare")
    start(old)
    with old._db:
        old._db.execute("ALTER TABLE auctions DROP COLUMN quiet_since")
        old._db.execute("ALTER TABLE auctions DROP COLUMN cancelled")
        old._db.execute("DROP TABLE auction_bidders")
    old.close()
    new = Inventory(tmp_path / "cats.db")
    assert len(new.open_auctions()) == 1
    new.close()


class FakeChannel:
    """The channel an auction is in, which the bot posts the result to."""
    guild = SimpleNamespace(get_member={1: ALICE, 2: BOB, 3: CARL}.get)

    def __init__(self):
        self.edits, self.posts = [], []

    def get_partial_message(self, message_id):
        async def edit(*, embed, view):
            self.edits.append(embed)
        return SimpleNamespace(edit=edit)

    async def send(self, content, *, allowed_mentions):
        self.posts.append((content, allowed_mentions))


async def click(cog, view, label, user):
    """Click a button the way Discord does after a restart: only its custom ID is left."""
    button = next(item.item for item in view.children if item.item.label.startswith(label))
    i = FakeInteraction(user=user, guild=FakeChannel.guild, message=SimpleNamespace(jump_url="https://link"),
                        client=SimpleNamespace(get_cog=lambda name: cog))
    match = AuctionButton.__discord_ui_compiled_template__.fullmatch(button.custom_id)
    await (await AuctionButton.from_custom_id(i, button, match)).callback(i)
    return i


async def test_auction_message(inventory):
    channel = FakeChannel()
    cog = Auctions(SimpleNamespace(get_channel=lambda channel_id: channel), inventory)
    i = FakeInteraction(user=ALICE)
    await Auctions.cat_auction.callback(cog, i, "Beta Cat", 5)
    assert i.last.content == "Beta Cat is a special cat, so it can't be auctioned."
    await Auctions.cat_auction.callback(cog, i, "shrimp", 2**53)  # the biggest number Discord lets them type
    assert i.last.content == "That's too long, even for a cat auction." and inventory.has(1, "Shrimp")
    await Auctions.cat_auction.callback(cog, i, "shrimp", 60 * 24 * 365)
    posted, notice = i.sent[-2:]
    first_view = posted.view
    assert posted.embed.title == "Alice is auctioning Shrimp ×1" and "**300** points" in posted.embed.description
    assert "24 hours" in posted.embed.footer.text and "24 hours" in notice.content and notice.ephemeral

    i = await click(cog, first_view, "Bid 300", BOB)
    assert "by <@2> (1 bid)" in i.last.embed.description
    view = i.last.view
    i = await click(cog, first_view, "Bid 300", CARL)  # clicked just after Bob: it mustn't bid more than it said
    assert i.last.content == "⚠️ You have to bid at least 315 points now." and i.last.ephemeral
    i = await click(cog, view, "Bid 315", CARL)
    assert i.last.content.startswith("<@2> you've been outbid on [Shrimp ×1](https://link)!")
    assert i.last.allowed_mentions.users == [BOB]

    await cog.timer()
    assert not channel.posts  # there's time left
    inventory._db.execute("UPDATE auctions SET ends_at = ?", (NOW.replace(year=2020).isoformat(),))
    await cog.timer()
    await cog.timer()
    [(content, mentions)] = channel.posts
    assert content == "<@3> won **Shrimp ×1** from <@1> for **315** points!" and mentions.users == [CARL, ALICE]
    assert channel.edits[-1].title == "Auction over" and inventory.has(3, "Shrimp")


async def test_cancelling(inventory):
    cog = Auctions(SimpleNamespace(), inventory)
    i = FakeInteraction(user=ALICE)
    await Auctions.cat_auction.callback(cog, i, "Bombay", 30, 2)
    assert len(i.sent) == 1 and "24 hours" not in i.last.embed.footer.text  # too short for the 24-hour rule to matter
    view = i.last.view
    assert (await click(cog, view, "Cancel", BOB)).last.content == "Only Alice can cancel this auction."
    i = await click(cog, view, "Cancel", ALICE)
    assert i.last.embed.title == "Auction cancelled" and inventory.find(1, "Bombay").count == 2


async def test_cancelling_after_bids(inventory):
    cog = Auctions(SimpleNamespace(), inventory)
    i = FakeInteraction(user=ALICE)
    await Auctions.cat_auction.callback(cog, i, "Shrimp", 30)
    view = i.last.view
    i = await click(cog, view, "Bid 300", BOB)
    await click(cog, i.last.view, "Bid 315", CARL)
    i = await click(cog, view, "Cancel", ALICE)
    assert i.sent[0].embed.title == "Auction cancelled" and i.sent[0].view is None
    assert i.last.content == ("<@1> cancelled their auction of **Shrimp ×1**. <@3> got their **315** points back.\n"
                              "Bidders: <@3> <@2>")
    assert i.last.allowed_mentions.users == [CARL, BOB] and not i.last.ephemeral
    assert inventory.has(1, "Shrimp") and points(inventory) == [1000, 1000, 1000]
    i = await click(cog, view, "Cancel", ALICE)  # a double click
    assert i.last.content == "⚠️ This auction is over." and points(inventory) == [1000, 1000, 1000]


async def test_failing_to_post_gives_the_cats_back(inventory):
    i = FakeInteraction(user=ALICE)

    async def fail(*args, **kwargs):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="x"), "x")
    i.response.send_message = fail
    with pytest.raises(discord.HTTPException):
        await Auctions.cat_auction.callback(Auctions(SimpleNamespace(), inventory), i, "Shrimp", 5)
    assert inventory.has(1, "Shrimp")


async def test_auction_house(inventory):
    cog = Auctions(SimpleNamespace(), inventory)
    i = FakeInteraction()
    await Auctions.cat_auction_house.callback(cog, i)
    assert i.last.content == "There are no auctions right now. Start one with /catauction!"
    auction = start(inventory)
    inventory.set_auction_message(auction.id, 99)
    inventory.record(2, "Siamese", "common")
    sooner = inventory.start_auction(2, "Bob", "Siamese", 1, 25, NOW + timedelta(minutes=1), 5, NOW)
    inventory.bid(auction.id, 3, "Carl", 300, NOW)
    await Auctions.cat_auction_house.callback(cog, i)
    first, second = i.last.embed.description.split("\n\n")
    assert "Siamese ×1" in first and "Starting bid: **25** points" in first
    assert "[**Shrimp ×1**](https://discord.com/channels/1/5/99) from <@1>" in second and "by <@3> (1 bid)" in second
    inventory.finish_auction(sooner.id)
    await Auctions.cat_auction_house.callback(cog, i)
    assert "Siamese" not in i.last.embed.description

    for user_id in range(100, 160):  # too many to fit in one message
        inventory.record(user_id, "Bombay", "common")
        inventory.start_auction(user_id, "x", "Bombay", 1, 25, NOW + timedelta(minutes=9), 5, NOW)
    await Auctions.cat_auction_house.callback(cog, i)
    shown = i.last.embed.description.count("ends <t:")
    assert len(i.last.embed.description) <= 4096 and i.last.embed.footer.text.startswith(f"And {61 - shown} more.")
