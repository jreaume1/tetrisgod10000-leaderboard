"""One message for each /catshop shopping trip: the newest cat someone bought, then a summary once they stop."""
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import discord

from tetrisbot.cats.catalog import CustomCat
from tetrisbot.cats.embeds import collection_footer, shopping_summary_embed
from tetrisbot.cats.inventory import Inventory
from tetrisbot.cats.points import cat_day

log = logging.getLogger(__name__)

DONE_SHOPPING_SECONDS = 15  # someone who hasn't bought another cat for this long has stopped, so the summary goes up
SAME_TRIP = timedelta(minutes=15)  # a cat bought this soon after the last one joins its message


@dataclass
class ShoppingTrip:
    """The shop cats someone buys in a row in one channel."""
    user: discord.abc.User
    old_rank: int | None  # their leaderboard place before the first cat
    cats: list[CustomCat] = field(default_factory=list)
    message: discord.Message | None = None  # about the newest cat, and the only one still up
    last_bought: datetime | None = None
    timer: asyncio.Task | None = None


class ShoppingTrips:
    """Everyone's shopping trips. The cats in one share a message, so buying a lot doesn't flood the channel."""

    def __init__(self, inventory: Inventory, assets_dir: Path) -> None:
        self.inventory = inventory
        self.assets_dir = assets_dir
        self._trips: dict[tuple[int, int | None], ShoppingTrip] = {}  # (user, channel) -> their newest trip

    async def add(self, interaction: discord.Interaction, cat: CustomCat, message: discord.Message,
                  old_rank: int | None) -> None:
        """Add a cat someone just bought, which `message` shows, and delete the message about the one before it."""
        key = (interaction.user.id, interaction.channel_id)
        trip, old_message = self._trips.get(key), None
        if trip is not None and interaction.created_at - trip.last_bought <= SAME_TRIP:
            trip.timer.cancel()
            old_message = trip.message
        else:
            trip = self._trips[key] = ShoppingTrip(interaction.user, old_rank)
        trip.cats.append(cat)
        trip.message, trip.last_bought = message, interaction.created_at
        trip.timer = asyncio.create_task(self._finish_later(trip))
        if old_message is not None:
            try:
                await old_message.delete()
            except discord.HTTPException:
                log.warning("Couldn't delete the message about the cat someone bought before", exc_info=True)

    async def finish_all(self) -> None:
        """Show every summary that's still waiting, because the timers stop when the bot does."""
        for trip in list(self._trips.values()):
            if not trip.timer.done():
                trip.timer.cancel()
                await self._show_summary(trip)

    async def _finish_later(self, trip: ShoppingTrip) -> None:
        await asyncio.sleep(DONE_SHOPPING_SECONDS)
        await self._show_summary(trip)

    async def _show_summary(self, trip: ShoppingTrip) -> None:
        """Turn a trip's message into a list of every cat in it. With one cat, the message already says it all."""
        if len(trip.cats) == 1:
            return
        user, spent = trip.user, sum(cat["price"] for cat in trip.cats)
        rank = self.inventory.rank(user.id)
        climbed = trip.old_rank is not None and rank is not None and rank < trip.old_rank
        footer = collection_footer(1, rank if climbed else None, self.inventory.different_count(user.id), new=len(trip.cats))
        points = self.inventory.wallet(user.id, cat_day(trip.last_bought)).points
        try:
            embed, picture = shopping_summary_embed(trip.cats, points, footer, self.assets_dir)
            await trip.message.edit(content=f"🛒 {user.mention} bought {len(trip.cats)} shop cats for {spent:,} points!",
                                    embed=embed, attachments=[picture])
        except (discord.HTTPException, FileNotFoundError):
            log.warning("Couldn't show the summary of what %s bought", user.display_name, exc_info=True)
