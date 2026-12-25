"""/undosale: lets mods give someone back the cats they sold by accident."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.inventory import CantUndo, Inventory, Sale
from tetrisbot.cats.panel_embeds import cat_list, undo_sale_embed
from tetrisbot.cats.points import EASTERN, cat_day
from tetrisbot.checks import can_give_cats
from tetrisbot.commands.panels import MENU_LIMIT, CatPanel

log = logging.getLogger(__name__)


def sale_option(sale: Sale, chosen: bool) -> discord.SelectOption:
    """One sale in the menu. Menus can't show times in the reader's own time zone, so it's in Eastern."""
    when = sale.sold_at.astimezone(EASTERN)
    count = sum(sale.cats.values())
    return discord.SelectOption(
        label=f"{when:%b} {when.day}, {when:%I:%M %p} ET: {count} cat{'s' if count != 1 else ''} for {sale.points:,} points",
        description=cat_list(sale.cats)[:100], value=str(sale.id), default=chosen)


class SalePicker(discord.ui.Select["UndoSalePanel"]):
    """Chooses which sale to look at."""

    def __init__(self) -> None:
        super().__init__(row=0, placeholder="Pick a sale")

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.sale_id = int(self.values[0])
        await self.view.show(interaction)


class UndoSalePanel(CatPanel):
    """The /undosale panel. `user` is the mod using it and `player` is whose sales it lists."""

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, player: discord.Member) -> None:
        super().__init__(inventory, interaction)
        self.player = player
        self.picker = SalePicker()
        # Starts on the newest sale. After an undo nothing is picked, so a double click can't undo a second sale
        self.sale_id: int | None = next((sale.id for sale in inventory.sales(player.id, 1)), None)

    def refresh(self, note: str = "") -> discord.Embed:
        sales = self.inventory.sales(self.player.id, MENU_LIMIT)
        sale = next((sale for sale in sales if sale.id == self.sale_id), None)
        points = self.inventory.wallet(self.player.id, cat_day(self.last_interaction.created_at)).points
        spent = sale is not None and points < sale.points
        self.clear_items()
        if sales:  # Discord doesn't allow an empty menu
            self.picker.options = [sale_option(each, each.id == self.sale_id) for each in sales]
            self.add_item(self.picker)
        self.undo.disabled = sale is None or spent
        self.add_item(self.undo)
        if spent:
            self.override.label = f"Override: undo anyway ({points - sale.points:,} points)"
            self.add_item(self.override)
        return undo_sale_embed(self.player.display_name, sale, points, note, any_sales=bool(sales))

    @discord.ui.button(label="Undo this sale", style=discord.ButtonStyle.success, row=1)
    async def undo(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self.undo_sale(interaction, override=False)

    @discord.ui.button(label="Override: undo anyway", style=discord.ButtonStyle.danger, row=1)
    async def override(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        """Undo it even though they've spent the points, which leaves them below zero."""
        await self.undo_sale(interaction, override=True)

    async def undo_sale(self, interaction: discord.Interaction, *, override: bool) -> None:
        if self.sale_id is None:  # e.g. a double click: the first one already undid it
            await self.show(interaction)
            return
        try:
            sale, points = self.inventory.undo_sale(self.sale_id, override=override)
        except CantUndo:  # another mod undid it, or they spent the points while this was open
            await self.show(interaction, "⚠️ Something changed while this was open, so nothing was undone.")
            return
        self.sale_id = None
        log.info("%s (%s) undid a sale by %s (%s)%s: gave back %s and took %s points, leaving %s",
                 self.user.display_name, self.user.id, self.player.display_name, self.player.id,
                 " with the override" if override else "",
                 ", ".join(f"{name} ×{n}" for name, n in sale.cats.items()), sale.points, points)
        count = sum(sale.cats.values())
        await self.show(interaction, f"✅ Gave back {count} cat{'s' if count != 1 else ''} and took **{sale.points:,}** points.")


class UndoSales(commands.Cog):
    """Undoing cat sales."""

    def __init__(self, inventory: Inventory) -> None:
        self.inventory = inventory

    @app_commands.command(name="undosale", description="Give someone back the cats they sold, and take back the points.")
    @app_commands.guild_only()
    # Hidden from everyone except admins; let the GIVE_CAT_ROLES see it in
    # Server Settings -> Integrations -> Tetrisbot10000 -> /undosale
    @app_commands.default_permissions(administrator=True)
    @app_commands.check(can_give_cats)
    async def undo_sale(self, interaction: discord.Interaction, user: discord.Member) -> None:
        """Opens the panel for undoing someone's sales, which only the mod can see.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member
            who sold the cats.
        """
        panel = UndoSalePanel(self.inventory, interaction, user)
        await interaction.response.send_message(embed=panel.refresh(), view=panel, ephemeral=True)
