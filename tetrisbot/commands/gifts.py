"""The special cats people get the first time they auction, sell, buy or trade."""
import logging
from pathlib import Path

import discord

from tetrisbot.cats.catalog import SPECIAL_CATS
from tetrisbot.cats.embeds import custom_cat_embed
from tetrisbot.cats.inventory import Inventory
from tetrisbot.config import ASSETS_DIR

log = logging.getLogger(__name__)

# What each cat is for, as the announcement says it
FIRST_TIME_CATS: dict[str, str] = {
    "Auction Cat": "starting their first auction",
    "Seller Cat": "their first sale",
    "Marketplace Cat": "buying their first shop cat",
    "Trader Cat": "their first trade",
}


async def give_first_time_cat(interaction: discord.Interaction, inventory: Inventory, name: str,
                              *users: discord.abc.User, assets_dir: Path = ASSETS_DIR) -> None:
    """Give one of the FIRST_TIME_CATS to whoever doesn't have it yet, and show it in the channel.

    Special cats can't be sold or traded away, so having it means this isn't their first time.
    Call it after replying to the interaction. A problem here never undoes what they just did.
    """
    cat = SPECIAL_CATS[name]
    new = [user for user in users if not inventory.has(user.id, name)]
    if not new:
        return
    try:
        embed, image = custom_cat_embed(cat, assets_dir)
    except FileNotFoundError:
        log.warning("Can't give %s: assets/%s is missing", name, cat["photo"])
        return
    for user in new:
        inventory.record(user.id, name, cat["tier"])
        log.info("%s (%s) got %s for %s", user.display_name, user.id, name, FIRST_TIME_CATS[name])
    embed.set_footer(text=cat["gift_footer"])
    try:
        await interaction.followup.send(
            f"🎁 {' and '.join(user.mention for user in new)} got a special cat for {FIRST_TIME_CATS[name]}!",
            embed=embed, file=image, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.warning("Couldn't show %s, but they have it", name, exc_info=True)
