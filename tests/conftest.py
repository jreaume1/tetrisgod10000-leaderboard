"""Shared test setup."""
import asyncio
import inspect

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """Run `async def` tests in a fresh event loop (so no async plugin is needed)."""
    if not inspect.iscoroutinefunction(pyfuncitem.obj):
        return None
    arguments = {name: pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
    asyncio.run(pyfuncitem.obj(**arguments))
    return True


# Fake Discord objects for command tests ---------------------------------------

from dataclasses import dataclass, field  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from typing import Any  # noqa: E402

import discord  # noqa: E402


class FakeMember(discord.Member):
    """A server member with only what the commands look at."""

    def __init__(self, user_id: int = 1, name: str = "Alice", role_ids: tuple[int, ...] = (),
                 admin: bool = False) -> None:
        self._fake = SimpleNamespace(id=user_id, name=name, roles=[SimpleNamespace(id=r) for r in role_ids],
                                     admin=admin)

    id = property(lambda self: self._fake.id)
    bot = False
    display_name = property(lambda self: self._fake.name)
    mention = property(lambda self: f"<@{self._fake.id}>")
    roles = property(lambda self: self._fake.roles)
    guild_permissions = property(lambda self: discord.Permissions(administrator=self._fake.admin))


class FakeTextChannel(discord.TextChannel):
    """A text channel with just a name."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.edits: list[discord.Embed] = []  # edits to messages in this channel, newest last

    def get_partial_message(self, message_id, /):
        async def edit(*, embed=None, view=None):
            self.edits.append(embed)
        return SimpleNamespace(id=message_id, edit=edit)


@dataclass
class Sent:
    """One message the bot sent."""
    how: str  # "send" (first reply), "edit", "followup", "defer", or "channel" (a normal message, not a reply)
    content: str | None = None
    embed: discord.Embed | None = None
    file: discord.File | None = None
    ephemeral: bool = False
    allowed_mentions: discord.AllowedMentions | None = None
    view: discord.ui.View | None = None
    deleted: bool = False

    async def edit(self, *, content=None, embed=None, attachments=()):
        self.content, self.embed, self.file = content, embed, next(iter(attachments), None)

    async def delete(self):
        self.deleted = True


@dataclass
class FakeInteraction:
    """Records every reply, like a real slash command interaction would send them."""
    user: FakeMember = field(default_factory=FakeMember)
    channel: Any = field(default_factory=lambda: FakeTextChannel("cat-fact"))
    command: Any = None
    guild_id: int = 1
    channel_id: int = 5
    message: Any = None  # the message a clicked button is on
    guild: Any = None
    client: Any = None
    created_at: datetime = field(default=datetime(2026, 12, 20, tzinfo=timezone.utc))  # not Christmas: no gift
    sent: list[Sent] = field(default_factory=list)

    def __post_init__(self) -> None:
        outer = self

        class Response:
            async def send_message(self, content=None, *, embed=None, file=None, ephemeral=False,
                                   allowed_mentions=None, view=None):
                outer.sent.append(Sent("send", content, embed, file, ephemeral, allowed_mentions, view))
                return SimpleNamespace(message_id=len(outer.sent))

            async def edit_message(self, content=None, *, embed=None, view=None, attachments=()):
                outer.sent.append(Sent("edit", content, embed, next(iter(attachments), None), view=view))

            async def defer(self, **kwargs):
                outer.sent.append(Sent("defer"))

        class Followup:
            async def send(self, content=None, *, embed=None, file=None, ephemeral=False, allowed_mentions=None):
                outer.sent.append(Sent("followup", content, embed, file, ephemeral, allowed_mentions))

        async def edit_original_response(content=None, *, embed=None, view=None, attachments=()):
            outer.sent.append(Sent("edit", content, embed, next(iter(attachments), None), view=view))

        async def channel_send(content=None, *, embed=None, file=None, allowed_mentions=None):
            outer.sent.append(Sent("channel", content, embed, file, allowed_mentions=allowed_mentions))
            return outer.last

        self.channel.send = channel_send
        self.edit_original_response = edit_original_response
        self.response = Response()
        self.followup = Followup()

    @property
    def last(self) -> Sent:
        return self.sent[-1]


@pytest.fixture(autouse=True)
def instant_spin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't wait for the spin animation."""
    from tetrisbot.commands import spin
    monkeypatch.setattr(spin, "SPIN_DELAYS", (0, 0))
    monkeypatch.setattr(spin, "SPIN_HOLD", 0)


# A fixed set of cats for tests that check exact counts ------------------------

from tetrisbot.cats import embeds, rolls  # noqa: E402
from tetrisbot.cats.catalog import TIER_CHANCE, CustomCat  # noqa: E402


def sample_cat(name: str, tier: str, **extra: Any) -> CustomCat:
    return {"name": name, "tier": tier, "title": name, "photo": "x.jpg", "facts": ["x"], **extra}


# Not the real list on purpose: adding a cat to CUSTOM_CATS must not change what these tests expect
SAMPLE_CATS: list[CustomCat] = [
    sample_cat("Pingus", "legendary", weight=0.5),
    sample_cat("Snow Leopard Mei Mei", "legendary"),
    sample_cat("Slungus", "epic", weight=0.5, hidden=True),
    sample_cat("Mr. Penis", "epic"),
    sample_cat("Pibble", "epic"),
    sample_cat("Gill Davis", "epic"),
    sample_cat("EVUL FROG", "rare", weight=0.5, hidden=True),
    sample_cat("Shrimp", "rare"),
    sample_cat("Turkuś Cat", "rare"),
    sample_cat("Money Spread Cat", "rare"),
    sample_cat("Sonion", "uncommon"),
    sample_cat("Monty", "uncommon"),
]


@pytest.fixture
def sample_cats(monkeypatch: pytest.MonkeyPatch) -> list[CustomCat]:
    """Make the bot's messages use SAMPLE_CATS (12 famous cats) instead of the real list."""
    chances = rolls.build_cat_chances(SAMPLE_CATS, TIER_CHANCE)
    names = frozenset(cat["name"] for cat in SAMPLE_CATS)
    for module in (rolls, embeds):
        monkeypatch.setattr(module, "CAT_CHANCES", chances)
        monkeypatch.setattr(module, "ROLLABLE_NAMES", names)
    monkeypatch.setattr(embeds, "SHOP_CATS", [])
    return SAMPLE_CATS
