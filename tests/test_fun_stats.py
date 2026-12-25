"""Tests for /ily, /undress and /getstats."""
from conftest import FakeInteraction, FakeMember, FakeTextChannel

from tetrisbot.commands.fun import Fun
from tetrisbot.commands.stats import Stats
from tetrisbot.config import NO_PING_ROLES, TGOD_DISCORD_USER_ID

PINGUS_HR = NO_PING_ROLES["Pingus HR"]


async def test_ily_default_no_ping_tgod():
    i = FakeInteraction()
    await Fun.ily.callback(Fun(), i, None)
    assert i.last.content == f"I love you <@{TGOD_DISCORD_USER_ID}>!"
    assert i.last.allowed_mentions.users is False


async def test_ily_pings_normal_user():
    bob = FakeMember(2, "Bob")
    i = FakeInteraction()
    await Fun.ily.callback(Fun(), i, bob)
    assert i.last.content == "I love you <@2>!"
    assert i.last.allowed_mentions.users == [bob]


async def test_ily_no_ping_role():
    i = FakeInteraction()
    await Fun.ily.callback(Fun(), i, FakeMember(2, "Bob", (PINGUS_HR,)))
    assert i.last.allowed_mentions.users is False


async def test_undress_self_no_ping_role():
    i = FakeInteraction(user=FakeMember(1, "Alice", (PINGUS_HR,)))
    await Fun.undress.callback(Fun(), i, None)
    assert i.last.content == "gET fUCkIN nAKeD <@1>!!!1!1!!"
    assert i.last.allowed_mentions.users is False


async def test_undress_pings_normal():
    bob = FakeMember(2, "Bob")
    i = FakeInteraction()
    await Fun.undress.callback(Fun(), i, bob)
    assert i.last.content == "gET fUCkIN nAKeD <@2>!!!1!1!!"
    assert i.last.allowed_mentions.users == [bob]


async def test_getstats_channel_message():
    i = FakeInteraction(channel=FakeTextChannel("cat-fact"))
    await Stats.get_stats.callback(Stats(), i, None, None)
    assert (i.last.content, i.last.ephemeral) == ("Please use this command in the #bot-test text channel.", True)
    i = FakeInteraction(channel=FakeTextChannel("bot-test"))
    await Stats.get_stats.callback(Stats(), i, "kills", None)
    assert (i.last.content, i.last.ephemeral) == ("Alice's kills stats: ", True)
