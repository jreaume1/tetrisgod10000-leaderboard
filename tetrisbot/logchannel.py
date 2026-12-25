"""Copy the bot's log to a Discord text channel (#bot-logs), a few lines per message.

Log with `extra=ALERT` to post a line as its own bold message instead, so it stands out
(the bot uses this when it starts, stops or reconnects).

When something is logged at ERROR or above, the handler can also ping a role (the developers)
after posting the lines, at most once per cooldown so an error loop doesn't spam them.
"""
import asyncio
import logging
import sys
import time
from collections import deque
from collections.abc import Iterable

import discord

MESSAGE_LIMIT = 2000
FENCE = "```"
# Room for a line inside one message's code block: "```\n" + line + "\n```"
LINE_LIMIT = MESSAGE_LIMIT - len(FENCE) * 2 - 2
# Pass as `extra=` when logging to post the line as an alert
ALERT = {"alert": True}
# Don't ping the developers again within this many seconds of the last ping
PING_COOLDOWN = 300.0


def to_messages(lines: Iterable[str]) -> list[str]:
    """Pack log lines into as few code-block messages as fit Discord's 2000 character limit."""
    messages: list[str] = []
    current: list[str] = []
    size = 0
    for line in lines:
        line = line.replace(FENCE, "`\u200b``")  # a ``` in the log would end the code block early
        if len(line) > LINE_LIMIT:
            line = line[:LINE_LIMIT - 1] + "…"
        added = len(line) + (1 if current else 0)
        if current and size + added > LINE_LIMIT:
            messages.append(f"{FENCE}\n" + "\n".join(current) + f"\n{FENCE}")
            current, size = [], 0
            added = len(line)
        current.append(line)
        size += added
    if current:
        messages.append(f"{FENCE}\n" + "\n".join(current) + f"\n{FENCE}")
    return messages


class ChannelLogHandler(logging.Handler):
    """Keeps log lines until `flush_to` posts them in every channel with the given name.

    Logging only stores the line, so it never waits on Discord. Lines logged before the bot
    connects are kept and posted once it's ready; past `max_lines` the oldest are dropped.
    """

    def __init__(self, channel_name: str, level: int = logging.INFO, max_lines: int = 1000, *,
                 ping_role_id: int | None = None, ping_cooldown: float = PING_COOLDOWN) -> None:
        super().__init__(level)
        self.channel_name = channel_name
        # Role pinged when an error is logged; None to never ping
        self.ping_role_id = ping_role_id
        self.ping_cooldown = ping_cooldown
        self.errors_since_flush = 0
        self._last_ping: float | None = None
        # (is_alert, text) in the order they were logged
        self.pending: deque[tuple[bool, str]] = deque(maxlen=max_lines)
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s",
                                            "%Y-%m-%d %H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.levelno >= logging.ERROR:
                self.errors_since_flush += 1
            if getattr(record, "alert", False):
                when = self.formatter.formatTime(record, self.formatter.datefmt)
                text = f"**{record.getMessage()}** · {when}".replace("@", "@\u200b")
                self.pending.append((True, text[:MESSAGE_LIMIT]))
            else:
                self.pending.append((False, self.format(record)))
        except Exception:
            self.handleError(record)

    def channels(self, bot: discord.Client) -> list[discord.TextChannel]:
        return [channel for guild in bot.guilds for channel in guild.text_channels
                if channel.name == self.channel_name]

    async def flush_to(self, bot: discord.Client) -> None:
        """Post every waiting line. Does nothing until the bot is connected."""
        if not self.pending or not bot.is_ready():
            return
        messages: list[str] = []
        lines: list[str] = []
        while self.pending:
            is_alert, text = self.pending.popleft()
            if is_alert:
                messages += to_messages(lines) + [text]
                lines = []
            else:
                lines.append(text)
        messages += to_messages(lines)
        mentions = discord.AllowedMentions.none()
        ping = self.ping_message()
        if ping is not None:
            messages.append(ping)
            mentions = discord.AllowedMentions(everyone=False, users=False,
                                               roles=[discord.Object(self.ping_role_id)])
        channels = self.channels(bot)
        for message in messages:
            for channel in channels:
                try:
                    await channel.send(message, allowed_mentions=mentions)
                except discord.HTTPException as error:
                    # Not logged: a failure would be posted again, fail again, and loop forever
                    print(f"Couldn't post to #{self.channel_name} in {channel.guild}: {error}", file=sys.stderr)

    def ping_message(self) -> str | None:
        """The developer ping for errors logged since the last flush, or None if there's nothing to ping."""
        errors, self.errors_since_flush = self.errors_since_flush, 0
        if not errors or self.ping_role_id is None:
            return None
        now = time.monotonic()
        if self._last_ping is not None and now - self._last_ping < self.ping_cooldown:
            return None
        self._last_ping = now
        what = "an error" if errors == 1 else f"{errors} errors"
        return f"<@&{self.ping_role_id}> 🚨 Something broke: {what} logged above."

    async def run(self, bot: discord.Client, every: float = 3.0) -> None:
        """Post waiting lines every few seconds until cancelled."""
        while True:
            await asyncio.sleep(every)
            try:
                await self.flush_to(bot)
            except Exception as error:  # keep the loop alive whatever happens
                print(f"Couldn't post to #{self.channel_name}: {error!r}", file=sys.stderr)
