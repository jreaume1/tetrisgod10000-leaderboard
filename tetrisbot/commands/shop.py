"""/sellcats, /catshop and /catpointleaderboard: turn duplicate cats into points, and points into cats you can't
get anywhere else."""
import logging
from collections.abc import Mapping
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME, SHOP_CATS, CustomCat
from tetrisbot.cats.embeds import custom_cat_embed, leaderboard_page_count, points_leaderboard_embed
from tetrisbot.cats.inventory import CantBuy, Inventory, NotEnoughSpares
from tetrisbot.cats.panel_embeds import sell_embed, sell_review_embed, shop_embed, tier_emoji
from tetrisbot.cats.points import SELL_VALUE, cat_day, sale_total, sell_value
from tetrisbot.cats.tradeup import spare_cats
from tetrisbot.checks import WRONG_CHANNEL, in_bot_channel
from tetrisbot.commands.cats import save_with_footer
from tetrisbot.commands.gifts import give_first_time_cat
from tetrisbot.commands.panels import MENU_LIMIT, AmountPanel, CatPanel
from tetrisbot.config import ASSETS_DIR

log = logging.getLogger(__name__)


class SellPanel(AmountPanel):
    """The /sellcats panel. One sale can mix cats from different tiers."""

    def __init__(self, inventory: Inventory, interaction: discord.Interaction) -> None:
        super().__init__(inventory, interaction, {tier: f"{tier_emoji(tier)} {tier.capitalize()}" for tier in SELL_VALUE})
        self.selling: dict[str, int] = {}
        self.points = 0  # what the panel says they'll get, so that's what they're paid
        self.asking = False  # True while they review the sale, before anything is sold
        self.clear.label = "Clear"
        self.clear.style = discord.ButtonStyle.secondary
        self.remove_item(self.go_back)
        self.remove_item(self.yes)
        self.usual_buttons = list(self.children)  # everything but the two review buttons

    @property
    def chosen(self) -> dict[str, int]:
        return self.selling

    def spares(self) -> dict[str, dict[str, int]]:
        """Their duplicates: tier -> cat -> how many can be sold."""
        cats = self.inventory.collection(self.user.id)
        return {tier: spare_cats(cats, tier) for tier in SELL_VALUE}

    def most(self, name: str) -> int:
        return next((cats[name] for cats in self.spares().values() if name in cats), 0)

    def store(self, name: str, count: int) -> None:
        if count:
            self.selling[name] = count
        else:
            self.selling.pop(name, None)

    def describe(self, name: str, count: int) -> str:
        return (f"{count} spare, {sell_value(name, self.tier):,} points each"
                + (f", selling {self.selling[name]}" if name in self.selling else ""))

    def emptied_tiers(self, spares: Mapping[str, Mapping[str, int]]) -> list[str]:
        """The tiers this sale takes every duplicate from."""
        return [tier for tier, cats in spares.items()
                if cats and all(self.selling.get(name) == count for name, count in cats.items())]

    def refresh(self, note: str = "") -> discord.Embed:
        spares = self.spares()
        tiers = {name: tier for tier, cats in spares.items() for name in cats}
        # Take out whatever they've traded away since they put it in
        self.selling = {name: min(count, spares[tiers[name]][name]) for name, count in self.selling.items() if name in tiers}
        self.points = sale_total(self.selling, tiers)
        self.clear_items()
        self.asking = self.asking and bool(self.selling)
        if self.asking:
            self.yes.label = f"Yes, sell for {self.points:,} points"
            self.add_item(self.go_back)
            self.add_item(self.yes)
            # A single cat doesn't need the warning, even if it's their only duplicate
            emptied = self.emptied_tiers(spares) if sum(self.selling.values()) > 1 else []
            everything = all(tier in emptied for tier, cats in spares.items() if cats)
            return sell_review_embed(self.selling, self.points, emptied, everything, self.take_note(note))
        for button in self.usual_buttons:
            self.add_item(button)
        self.update_controls(spares[self.tier])
        self.add_all.label = f"Add all {self.tier} (keep 1 of each)"
        self.add_all.disabled = all(self.selling.get(name) == count for name, count in spares[self.tier].items())
        self.confirm.disabled = not self.selling
        self.confirm.label = f"Review sale ({self.points:,} points)" if self.selling else "Review sale"
        wallet = self.inventory.wallet(self.user.id, cat_day(self.last_interaction.created_at))
        return sell_embed(self.tier, spares, self.selling, self.points, wallet, self.take_note(note), self.current)

    @discord.ui.button(label="Add all common (keep 1 of each)", style=discord.ButtonStyle.secondary, row=4)
    async def add_all(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        """Put in every duplicate from the open tier, which leaves them one of each cat."""
        self.selling.update(self.spares()[self.tier])
        await self.show(interaction)

    @discord.ui.button(label="Review sale", style=discord.ButtonStyle.success, row=4)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        """Show what they're about to sell. A double click just shows it again: only the "Yes" button sells."""
        self.asking = True
        await self.show(interaction)

    @discord.ui.button(label="Go back", style=discord.ButtonStyle.secondary, row=1)
    async def go_back(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.asking = False
        await self.show(interaction, "Nothing was sold. Your picks are still here.")

    @discord.ui.button(label="Yes, sell", style=discord.ButtonStyle.danger, row=1)
    async def yes(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.asking = False
        await self.sell(interaction)

    async def sell(self, interaction: discord.Interaction) -> None:
        sold, points = dict(self.selling), self.points
        if not sold:  # e.g. a double click: the first one already sold them
            await self.show(interaction)
            return
        try:
            self.inventory.sell(self.user.id, sold, points)
        except NotEnoughSpares:  # e.g. they traded these cats up in another panel
            await self.show(interaction, "⚠️ Your spare cats have changed, so nothing was sold.")
            return
        self.selling.clear()
        self.current = None
        count = sum(sold.values())
        log.info("%s (%s) sold %s for %s points", self.user.display_name, self.user.id,
                 ", ".join(f"{name} ×{n}" for name, n in sold.items()), points)
        await self.show(interaction)
        # Everyone in the channel sees this one. The name shows as a mention, but doesn't ping them
        await interaction.followup.send(
            f"{self.user.mention} sold {count} cat{'s' if count != 1 else ''} for {points:,} points :)",
            allowed_mentions=discord.AllowedMentions.none())
        await give_first_time_cat(interaction, self.inventory, "Seller Cat", self.user)


class ShopPicker(discord.ui.Select["ShopPanel"]):
    """Chooses a shop cat to look at and buy."""

    def __init__(self) -> None:
        super().__init__(row=0, placeholder="Look at a cat")

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected = CUSTOM_CAT_BY_NAME[self.values[0]]
        await self.view.show(interaction)


class ShopPanel(CatPanel):
    """The /catshop panel."""

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, *, assets_dir: Path = ASSETS_DIR) -> None:
        super().__init__(inventory, interaction, assets_dir=assets_dir)
        self.selected: CustomCat | None = None
        self.picker = ShopPicker()

    def refresh(self, note: str = "") -> discord.Embed:
        owned = {cat.name for cat in self.inventory.collection(self.user.id)}
        uses = self.inventory.catfact_uses(self.user.id)
        wallet = self.inventory.wallet(self.user.id, cat_day(self.last_interaction.created_at))
        cat = self.selected
        self.buy.label = f"Buy {cat['name'][:40]} for {cat['price']:,} points" if cat else "Buy"
        self.buy.disabled = (cat is None or cat["name"] in owned or wallet.points < cat["price"]
                             or uses < cat.get("uses_needed", 0))
        self.remove_item(self.picker)
        for_sale = [shop_cat for shop_cat in SHOP_CATS if shop_cat["name"] not in owned][:MENU_LIMIT]
        if for_sale:  # Discord doesn't allow an empty menu
            self.picker.options = [
                discord.SelectOption(label=shop_cat["name"], description=f"{shop_cat['price']:,} points",
                                     default=shop_cat is cat)
                for shop_cat in for_sale]
            self.add_item(self.picker)
        return shop_embed(wallet, owned, uses, note)

    async def show(self, interaction: discord.Interaction, note: str = "") -> None:
        """Update the panel in reply to a click, with the selected cat's picture."""
        self.last_interaction = interaction
        embed = self.refresh(note)
        pictures = []
        if self.selected:
            photo = self.selected["photo"]
            try:
                pictures.append(discord.File(self.assets_dir / photo, filename=photo))
            except FileNotFoundError:
                log.warning("%s is in the shop but assets/%s is missing", self.selected["name"], photo)
            else:
                embed.set_image(url=f"attachment://{photo}")
        await interaction.response.edit_message(embed=embed, view=self, attachments=pictures)

    @discord.ui.button(label="Buy", style=discord.ButtonStyle.success, row=1)
    async def buy(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.refresh()
        cat = self.selected
        if cat is None or self.buy.disabled:  # e.g. a double click: the first one already bought it
            await self.show(interaction)
            return
        try:
            # first, so a missing picture fails before they pay
            embed, image = custom_cat_embed(cat, self.assets_dir)
        except FileNotFoundError:
            await self.show(interaction, f"⚠️ {cat['name']}'s picture is missing, so you can't buy it right now. Sorry!")
            return
        try:
            footer = save_with_footer(self.inventory, self.user.id, lambda: self.inventory.buy(
                self.user.id, cat["name"], cat["tier"], cat["price"]))
        except CantBuy:
            await self.show(interaction, "⚠️ Your points have changed, so nothing was bought.")
            return
        self.selected = None
        log.info("%s (%s) bought %s for %s points", self.user.display_name, self.user.id, cat["name"], cat["price"])
        await self.show(interaction, f"🎉 You bought **{cat['name']}**!")
        embed.set_footer(text=footer)
        await interaction.followup.send(f"🛒 {self.user.mention} bought a shop cat for {cat['price']:,} points!",
                                        embed=embed, file=image)
        await give_first_time_cat(interaction, self.inventory, "Marketplace Cat", self.user)


class Shop(commands.Cog):
    """Selling duplicate cats and buying shop cats."""

    def __init__(self, inventory: Inventory, *, assets_dir: Path = ASSETS_DIR) -> None:
        self.inventory = inventory
        self.assets_dir = assets_dir

    @app_commands.command(name="sellcats", description="Sell duplicate cats for points to spend in /catshop.")
    async def sell_cats(self, interaction: discord.Interaction) -> None:
        """Opens the panel for selling cats, which only the caller can see.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        if not self.inventory.different_count(interaction.user.id):
            await interaction.response.send_message("You haven't found any cats yet. Try /catfact!", ephemeral=True)
            return
        panel = SellPanel(self.inventory, interaction)
        await interaction.response.send_message(embed=panel.refresh(), view=panel, ephemeral=True)

    @app_commands.command(name="catshop", description="Your points, and the cats you can only get by spending them.")
    async def cat_shop(self, interaction: discord.Interaction) -> None:
        """Opens the cat shop, which only the caller can see.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        panel = ShopPanel(self.inventory, interaction, assets_dir=self.assets_dir)
        await interaction.response.send_message(embed=panel.refresh(), view=panel, ephemeral=True)

    @app_commands.command(name="catpointleaderboard", description="Shows who has the most cat points.")
    async def point_leaderboard(self, interaction: discord.Interaction,
                                page: app_commands.Range[int, 1, None] = 1) -> None:
        """Ranks everyone by the points they have now, so buying a shop cat moves them down.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        page: int
            which page of 10 to show. If not set, shows the top 10.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        entries = self.inventory.points_leaderboard()
        if not entries:
            await interaction.response.send_message("Nobody has any cat points yet. Try /catfact!")
            return
        pages = leaderboard_page_count(len(entries))
        if page > pages:
            await interaction.response.send_message(
                f"The cat point leaderboard only has {pages} page{'s' if pages != 1 else ''}.", ephemeral=True)
            return
        # Names show as mentions, but nobody on the board gets pinged
        await interaction.response.send_message(embed=points_leaderboard_embed(entries, interaction.user.id, page),
                                                allowed_mentions=discord.AllowedMentions.none())
