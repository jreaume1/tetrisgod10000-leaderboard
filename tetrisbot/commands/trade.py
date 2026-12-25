"""/cattrade: trade cats with another player, like Steam's trade window."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.inventory import FoundCat, Inventory, MissingCat
from tetrisbot.cats.panel_embeds import cat_list, offer_embed, tier_emoji, trade_done_embed, trade_embed
from tetrisbot.cats.trade import MAX_KINDS, TRADEABLE_TIERS, CatTrade
from tetrisbot.checks import WRONG_CHANNEL, in_bot_channel, mentions_for
from tetrisbot.commands.gifts import give_first_time_cat
from tetrisbot.commands.panels import AmountPanel

log = logging.getLogger(__name__)

TRADE_TIMEOUT = 600  # seconds without a click from either player before the trade closes
TRADE_COOLDOWN = 30  # seconds between uses of /cattrade, per person, since it pings someone


class TradeWindow(discord.ui.View):
    """The trade message in the channel, which both players use."""

    def __init__(self, inventory: Inventory, player: discord.Member, other: discord.Member) -> None:
        super().__init__(timeout=TRADE_TIMEOUT)
        self.inventory = inventory
        self.players = {player.id: player, other.id: other}
        self.trade = CatTrade(player.id, other.id)
        self.message: discord.PartialMessage | None = None  # set once it's posted
        self.reset_note = ""  # why the trade went back to not ready, shown until someone presses Ready

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in self.players:
            return True
        await interaction.response.send_message("This isn't your trade. Start one with /cattrade!", ephemeral=True)
        return False

    def refresh(self, note: str = "") -> discord.Embed:
        """Update the buttons to match the trade and return its message."""
        self.ready.disabled = self.trade.empty
        self.confirm.disabled = len(self.trade.ready) < len(self.players)
        return trade_embed(self.trade, self.names(), self.collections(), note or self.reset_note)

    def names(self) -> dict[int, str]:
        return {user_id: player.display_name for user_id, player in self.players.items()}

    def collections(self) -> dict[int, list[FoundCat]]:
        return {user_id: self.inventory.collection(user_id) for user_id in self.players}

    async def show(self, interaction: discord.Interaction, note: str = "") -> None:
        """Update the trade in reply to a click on it."""
        await interaction.response.edit_message(embed=self.refresh(note), view=self)

    async def cats_changed(self) -> None:
        """Update the trade after someone changed their side in their private panel."""
        self.timeout = TRADE_TIMEOUT  # clicks in the private panel keep the trade open too
        await self.edit_message(self.refresh(), self)

    async def edit_message(self, embed: discord.Embed, view: discord.ui.View | None) -> None:
        if self.message is None:
            return
        try:
            await self.message.edit(embed=embed, view=view)
        except discord.HTTPException:
            # The next click on the trade shows it as it is, and nothing moves until both confirm what they see
            log.warning("Couldn't update a trade message", exc_info=True)

    def close(self) -> None:
        """End the trade, so neither the window nor the private panels do anything anymore."""
        self.trade.over = True
        self.stop()

    @discord.ui.button(label="Change my cats", style=discord.ButtonStyle.primary)
    async def change(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        panel = OfferPanel(self.inventory, interaction, self)
        await interaction.response.send_message(embed=panel.refresh(), view=panel, ephemeral=True)

    @discord.ui.button(label="Ready", style=discord.ButtonStyle.secondary)
    async def ready(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        user_id = interaction.user.id
        if user_id not in self.trade.ready and self.trade.just_changed(user_id):
            await interaction.response.send_message(
                "The cats in this trade just changed. Take another look, then press Ready again.", ephemeral=True)
            return
        # Only changing the cats undoes this. Pressing Ready again doesn't: people do that when they come back
        # to Discord and aren't sure the first press counted
        if not self.trade.empty:
            self.trade.ready.add(user_id)
            self.reset_note = ""
        await self.show(interaction)

    @discord.ui.button(label="Confirm trade", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        trade = self.trade
        if len(trade.ready) < len(self.players) or trade.over:  # something changed just before the click
            await self.show(interaction)
            return
        trade.confirmed.add(interaction.user.id)
        if len(trade.confirmed) < len(self.players):
            await self.show(interaction)
            return
        first, second = trade.players
        names = self.names()
        try:
            self.inventory.trade(first, trade.offers[first], second, trade.offers[second])
        except MissingCat as missing:  # e.g. they sold it while the trade was open
            trade.reset(missing.user_id)
            for user_id, cats in self.collections().items():
                trade.keep_only(user_id, {cat.name: cat.count for cat in cats})
            await self.show(interaction, f"⚠️ {names[missing.user_id]} doesn't have all of those cats anymore, "
                                         "so nothing was traded.")
            return
        self.close()
        log.info("%s (%s) gave %s to %s (%s) for %s", names[first], first, cat_list(trade.offers[first]) or "nothing",
                 names[second], second, cat_list(trade.offers[second]) or "nothing")
        await interaction.response.edit_message(embed=trade_done_embed(trade, names, self.collections()), view=None)
        await give_first_time_cat(interaction, self.inventory, "Trader Cat", *self.players.values())

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.close()
        await interaction.response.edit_message(
            embed=discord.Embed(title="❌ Trade cancelled", color=discord.Color.red(),
                                description=f"{interaction.user.display_name} cancelled the trade. No cats were traded."),
            view=None)

    async def on_timeout(self) -> None:
        self.close()
        await self.edit_message(discord.Embed(title="⌛ Trade closed", color=discord.Color.light_grey(),
                                              description="Nobody touched this trade for a while. No cats were traded."),
                                None)


class OfferPanel(AmountPanel):
    """A player's private panel for choosing what they give."""

    closed_text = "This panel has closed. Press Change my cats on the trade to open it again."

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, window: TradeWindow) -> None:
        super().__init__(inventory, interaction,
                         {tier: f"{tier_emoji(tier)} {tier.capitalize()}" for tier in TRADEABLE_TIERS})
        self.window = window
        self.changed = False  # their side changed and the trade message doesn't show it yet

    @property
    def chosen(self) -> dict[str, int]:
        return self.window.trade.offers[self.user.id]

    def owned(self) -> dict[str, FoundCat]:
        """Their cats that can be traded, rarest first."""
        return {cat.name: cat for cat in self.inventory.collection(self.user.id) if cat.tier in TRADEABLE_TIERS}

    def most(self, name: str) -> int:
        cat = self.owned().get(name)
        return cat.count if cat else 0

    def store(self, name: str, count: int) -> None:
        someone_was_ready = bool(self.window.trade.ready)
        if not self.window.trade.put(self.user.id, name, count):
            self.note = f"⚠️ Each side can hold {MAX_KINDS} different cats. Take one out first."
            return
        self.changed = True
        if someone_was_ready:
            self.window.reset_note = f"⚠️ {self.user.display_name} changed their cats, so you both need to press Ready again."
            log.info("%s (%s) changed their cats after someone was ready, so the trade went back to not ready",
                     self.user.display_name, self.user.id)

    def describe(self, name: str, count: int) -> str:
        return f"You have {count}" + (" (your last one)" if count == 1 else "")

    def refresh(self, note: str = "") -> discord.Embed:
        owned = self.owned()
        self.update_controls({cat.name: cat.count for cat in owned.values() if cat.tier == self.tier})
        return offer_embed(self.chosen, owned, owned.get(self.current) if self.current else None, self.take_note(note))

    async def show(self, interaction: discord.Interaction, note: str = "") -> None:
        if self.window.trade.over:
            self.stop()
            await interaction.response.edit_message(content="This trade is over.", embed=None, view=None)
            return
        await super().show(interaction, note)
        if self.changed:
            self.changed = False
            await self.window.cats_changed()


class Trades(commands.Cog):
    """Trading cats between players."""

    def __init__(self, inventory: Inventory) -> None:
        self.inventory = inventory

    @app_commands.command(name="cattrade", description="Trade cats with someone. Nothing moves until you both confirm.")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, TRADE_COOLDOWN)
    async def cat_trade(self, interaction: discord.Interaction, user: discord.Member) -> None:
        """Opens a trade with another player in the channel.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member
            who to trade with.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        if user.id == interaction.user.id or user.bot:
            await interaction.response.send_message("Pick another player to trade with.", ephemeral=True)
            return
        window = TradeWindow(self.inventory, interaction.user, user)
        sent = await interaction.response.send_message(
            f"🤝 {interaction.user.display_name} wants to trade cats with {user.mention}!",
            embed=window.refresh(), view=window, allowed_mentions=mentions_for(user))
        window.message = interaction.channel.get_partial_message(sent.message_id)
