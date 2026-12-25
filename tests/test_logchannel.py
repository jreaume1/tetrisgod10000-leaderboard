"""Tests for posting the bot's log to #bot-logs."""
import logging
from types import SimpleNamespace

import discord

from tetrisbot.logchannel import ALERT, MESSAGE_LIMIT, ChannelLogHandler, to_messages


class FakeChannel(discord.TextChannel):
    def __init__(self, name: str) -> None:
        self.name = name
        self.guild = "Test Server"
        self.messages: list[str] = []

    async def send(self, content, **kwargs):
        assert kwargs["allowed_mentions"].everyone is False
        self.messages.append(content)


class FakeBot:
    def __init__(self, *channels: FakeChannel, ready: bool = True) -> None:
        self.guilds = [SimpleNamespace(text_channels=list(channels))]
        self.ready = ready

    def is_ready(self) -> bool:
        return self.ready


def record(message: str, level: int = logging.INFO) -> logging.LogRecord:
    return logging.LogRecord("tetrisbot.test", level, __file__, 1, message, None, None)


def test_short_lines_share_one_message():
    assert to_messages(["one", "two"]) == ["```\none\ntwo\n```"]


def test_long_log_splits_under_the_limit():
    messages = to_messages(["x" * 900] * 5)
    assert len(messages) == 3
    assert all(len(m) <= MESSAGE_LIMIT for m in messages)


def test_huge_line_is_cut_and_fences_escaped():
    [message] = to_messages(["```" + "y" * 5000])
    assert len(message) <= MESSAGE_LIMIT
    assert message.count("```") == 2  # only the code block's own fences


async def test_posts_only_to_the_log_channel():
    logs, chat = FakeChannel("bot-logs"), FakeChannel("cat-fact")
    handler = ChannelLogHandler("bot-logs")
    logger = logging.getLogger("tetrisbot.test")
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        logger.info("hello")
        logger.debug("ignored")
    finally:
        logger.removeHandler(handler)
    await handler.flush_to(FakeBot(logs, chat))
    assert len(logs.messages) == 1
    assert "INFO     tetrisbot.test: hello" in logs.messages[0]
    assert "ignored" not in logs.messages[0]
    assert chat.messages == []
    assert not handler.pending


async def test_waits_until_the_bot_is_ready():
    logs = FakeChannel("bot-logs")
    bot = FakeBot(logs, ready=False)
    handler = ChannelLogHandler("bot-logs")
    handler.handle(record("starting up"))
    await handler.flush_to(bot)
    assert logs.messages == []
    bot.ready = True
    await handler.flush_to(bot)
    assert "starting up" in logs.messages[0]


async def test_failed_send_does_not_raise_or_log(caplog):
    class BrokenChannel(FakeChannel):
        async def send(self, content, **kwargs):
            raise discord.HTTPException(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")

    handler = ChannelLogHandler("bot-logs")
    handler.handle(record("hello"))
    await handler.flush_to(FakeBot(BrokenChannel("bot-logs")))
    assert caplog.records == []


def test_keeps_only_the_newest_lines():
    handler = ChannelLogHandler("bot-logs", max_lines=2)
    for n in range(5):
        handler.handle(record(f"line {n}"))
    assert [text.endswith(f"line {n}") for (_, text), n in zip(handler.pending, (3, 4))] == [True, True]


async def test_alert_is_its_own_message_in_order():
    logs = FakeChannel("bot-logs")
    handler = ChannelLogHandler("bot-logs")
    logger = logging.getLogger("tetrisbot.test")
    logger.addHandler(handler)
    try:
        logger.info("before")
        logger.warning("🔄 restarting @everyone", extra=ALERT)
        logger.info("after")
    finally:
        logger.removeHandler(handler)
    await handler.flush_to(FakeBot(logs))
    assert len(logs.messages) == 3
    assert "before" in logs.messages[0] and "after" in logs.messages[2]
    assert logs.messages[1].startswith("**🔄 restarting @\u200beveryone** · ")
    assert "```" not in logs.messages[1]


class MentionRecordingChannel(FakeChannel):
    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.mentions: list[discord.AllowedMentions] = []

    async def send(self, content, **kwargs):
        await super().send(content, **kwargs)
        self.mentions.append(kwargs["allowed_mentions"])


async def test_error_pings_the_developer_role_after_the_log():
    logs = MentionRecordingChannel("bot-logs")
    handler = ChannelLogHandler("bot-logs", ping_role_id=42)
    handler.handle(record("fine"))
    handler.handle(record("boom", logging.ERROR))
    handler.handle(record("worse", logging.CRITICAL))
    await handler.flush_to(FakeBot(logs))
    assert "boom" in logs.messages[0]
    assert logs.messages[-1] == "<@&42> 🚨 Something broke: 2 errors logged above."
    assert [role.id for role in logs.mentions[-1].roles] == [42]
    assert logs.mentions[-1].users is False


async def test_no_ping_without_errors_or_role():
    logs = FakeChannel("bot-logs")
    quiet = ChannelLogHandler("bot-logs", ping_role_id=42)
    quiet.handle(record("just a warning", logging.WARNING))
    await quiet.flush_to(FakeBot(logs))
    no_role = ChannelLogHandler("bot-logs")
    no_role.handle(record("boom", logging.ERROR))
    await no_role.flush_to(FakeBot(logs))
    assert not any("<@&" in message for message in logs.messages)


async def test_pings_at_most_once_per_cooldown():
    logs = FakeChannel("bot-logs")
    bot = FakeBot(logs)
    handler = ChannelLogHandler("bot-logs", ping_role_id=42, ping_cooldown=300)
    for _ in range(3):
        handler.handle(record("boom", logging.ERROR))
        await handler.flush_to(bot)
    assert sum("<@&42>" in message for message in logs.messages) == 1
    handler.ping_cooldown = 0
    handler.handle(record("boom again", logging.ERROR))
    await handler.flush_to(bot)
    assert logs.messages[-1] == "<@&42> 🚨 Something broke: an error logged above."


async def test_command_log_shows_display_name(caplog):
    from conftest import FakeInteraction, FakeMember
    from tetrisbot.client import TetrisBot

    interaction = FakeInteraction(user=FakeMember(7, name="Server Nickname"))
    interaction.namespace = [("user", FakeMember(9, name="Bob's Nickname")), ("only_missing", True)]
    with caplog.at_level(logging.INFO, logger="tetrisbot.client"):
        await TetrisBot.on_app_command_completion(None, interaction, SimpleNamespace(qualified_name="catalog"))
    assert caplog.messages == [
        "Server Nickname (7) used /catalog user:Bob's Nickname (9) only_missing:True in #cat-fact"]
