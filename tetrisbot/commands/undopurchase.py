"""/undopurchase: lets mods undo a cat someone bought in /catshop by accident."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.inventory import CantUndo, Inventory, Purchase
from tetrisbot.cats.panel_embeds import undo_purchase_embed
from tetrisbot.cats.points import EASTERN, cat_day
from tetrisbot.checks import can_give_cats
from tetrisbot.commands.panels import MENU_LIMIT, CatPanel

log = logging.getLogger(__name__)


def purchase_option(purchase: Purchase, chosen: bool) -> discord.SelectOption:
    """One purchase in the menu. Menus can't show times in the reader's own time zone, so it's in Eastern."""
    when = purchase.bought_at.astimezone(EASTERN)
    return discord.SelectOption(label=purchase.cat_name, value=str(purchase.id), default=chosen,
                                description=f"{when:%b} {when.day}, {when:%I:%M %p} ET for {purchase.price:,} points")


class PurchasePicker(discord.ui.Select["UndoPurchasePanel"]):
    """Chooses which purchase to look at."""

    def __init__(self) -> None:
        super().__init__(row=0, placeholder="Pick a purchase")

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.purchase_id = int(self.values[0])
        await self.view.show(interaction)


class UndoPurchasePanel(CatPanel):
    """The /undopurchase panel. `user` is the mod using it and `player` is whose purchases it lists."""

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, player: discord.Member) -> None:
        super().__init__(inventory, interaction)
        self.player = player
        self.picker = PurchasePicker()
        # Starts on the newest one. After an undo nothing is picked, so a double click can't undo a second purchase
        self.purchase_id: int | None = next((purchase.id for purchase in inventory.purchases(player.id, 1)), None)

    def refresh(self, note: str = "") -> discord.Embed:
        purchases = self.inventory.purchases(self.player.id, MENU_LIMIT)
        purchase = next((each for each in purchases if each.id == self.purchase_id), None)
        points = self.inventory.wallet(self.player.id, cat_day(self.last_interaction.created_at)).points
        has_cat = purchase is not None and self.inventory.has(self.player.id, purchase.cat_name)
        self.remove_item(self.picker)
        if purchases:  # Discord doesn't allow an empty menu
            self.picker.options = [purchase_option(each, each.id == self.purchase_id) for each in purchases]
            self.add_item(self.picker)
        self.undo.disabled = not has_cat
        return undo_purchase_embed(self.player.display_name, purchase, points, note, has_cat=has_cat,
                                   any_purchases=bool(purchases))

    @discord.ui.button(label="Undo this purchase", style=discord.ButtonStyle.success, row=1)
    async def undo(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if self.purchase_id is None:  # e.g. a double click: the first one already undid it
            await self.show(interaction)
            return
        try:
            purchase, points = self.inventory.undo_purchase(self.purchase_id)
        except CantUndo:  # another mod undid it, or they traded the cat away while this was open
            await self.show(interaction, "⚠️ Something changed while this was open, so nothing was undone.")
            return
        self.purchase_id = None
        log.info("%s (%s) undid a purchase by %s (%s): took back %s and returned %s points, leaving %s",
                 self.user.display_name, self.user.id, self.player.display_name, self.player.id,
                 purchase.cat_name, purchase.price, points)
        await self.show(interaction, f"✅ Took back {purchase.cat_name} and returned **{purchase.price:,}** points.")


class UndoPurchases(commands.Cog):
    """Undoing shop purchases."""

    def __init__(self, inventory: Inventory) -> None:
        self.inventory = inventory

    @app_commands.command(name="undopurchase", description="Take back a shop cat someone bought, and return the points.")
    @app_commands.guild_only()
    # Hidden from everyone except admins; let the GIVE_CAT_ROLES see it in
    # Server Settings -> Integrations -> Tetrisbot10000 -> /undopurchase
    @app_commands.default_permissions(administrator=True)
    @app_commands.check(can_give_cats)
    async def undo_purchase(self, interaction: discord.Interaction, user: discord.Member) -> None:
        """Opens the panel for undoing someone's purchases, which only the mod can see.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member
            who bought the cat.
        """
        panel = UndoPurchasePanel(self.inventory, interaction, user)
        await interaction.response.send_message(embed=panel.refresh(), view=panel, ephemeral=True)
