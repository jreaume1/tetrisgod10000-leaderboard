"""/cattradeup: a private panel for swapping duplicate cats for a rarer one."""
import logging
from collections.abc import Callable
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.catalog import TIERS, CustomCat
from tetrisbot.cats.embeds import custom_cat_embed
from tetrisbot.cats.inventory import Inventory, NotEnoughSpares
from tetrisbot.cats.panel_embeds import shown_name, tier_emoji, trade_up_embed
from tetrisbot.cats.tradeup import TRADE_UPS, auto_fill, roll_trade_up, spare_cats
from tetrisbot.checks import WRONG_CHANNEL, in_bot_channel
from tetrisbot.commands.cats import save_with_footer
from tetrisbot.commands.panels import AmountPanel
from tetrisbot.commands.spin import build_reel, spin_frames
from tetrisbot.config import ASSETS_DIR

log = logging.getLogger(__name__)


class TradeUpPanel(AmountPanel):
    """The /cattradeup panel."""

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, *, assets_dir: Path = ASSETS_DIR,
                 roll: Callable[[str], CustomCat] = roll_trade_up) -> None:
        labels = {tier: f"{trade.cost} {tier_emoji(tier)} → 1 {tier_emoji(trade.reward_tier)}"
                  for tier, trade in TRADE_UPS.items()}
        super().__init__(inventory, interaction, labels, assets_dir=assets_dir)
        self.roll = roll
        # What's in for each trade-up, so looking at another tier doesn't lose it. A trade-up takes 20 cats at most,
        # so there are never more different cats than the take-out menu can list
        self.chosen_by_tier: dict[str, dict[str, int]] = {tier: {} for tier in TRADE_UPS}
        self.clear.label = "Clear"
        self.clear.style = discord.ButtonStyle.secondary

    @property
    def chosen(self) -> dict[str, int]:
        return self.chosen_by_tier[self.tier]

    def room(self) -> int:
        """How many more cats this trade-up needs."""
        return TRADE_UPS[self.tier].cost - sum(self.chosen.values())

    def spares(self) -> dict[str, int]:
        """The open tier's duplicates: cat -> how many can be traded."""
        return spare_cats(self.inventory.collection(self.user.id), self.tier)

    def most(self, name: str) -> int:
        return min(self.spares().get(name, 0), self.chosen.get(name, 0) + self.room())

    def store(self, name: str, count: int) -> None:
        if count:
            self.chosen[name] = count
        else:
            self.chosen.pop(name, None)

    def pick(self, names: list[str]) -> None:
        super().pick(names)
        if names and not self.room() and names[0] not in self.chosen:
            self.note = f"⚠️ All {TRADE_UPS[self.tier].cost} cats are in already. Take some out to make room for {names[0]}."

    def describe(self, name: str, count: int) -> str:
        return f"{count} spare" + (f", {self.chosen[name]} in" if name in self.chosen else "")

    def refresh(self, note: str = "") -> discord.Embed:
        cats = self.inventory.collection(self.user.id)
        spares = {tier: spare_cats(cats, tier) for tier in TRADE_UPS}
        # Take out whatever they've sold or traded away since they put it in
        self.chosen_by_tier = {
            tier: {name: min(count, spares[tier][name]) for name, count in chosen.items() if name in spares[tier]}
            for tier, chosen in self.chosen_by_tier.items()}
        self.update_controls(spares[self.tier])
        self.auto_fill.disabled = not spares[self.tier] or not self.room()
        self.confirm.disabled = self.room() > 0
        return trade_up_embed(self.tier, spares, self.chosen, {cat.name for cat in cats}, self.take_note(note), self.current)

    @discord.ui.button(label="Auto-fill", style=discord.ButtonStyle.secondary, row=4)
    async def auto_fill(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        for name, count in auto_fill(self.spares(), self.room(), dict(self.chosen)).items():
            self.put(name, self.chosen.get(name, 0) + count)
        await self.show(interaction)

    @discord.ui.button(label="Trade up!", style=discord.ButtonStyle.success, row=4)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        tier, spent = self.tier, dict(self.chosen)
        cost = TRADE_UPS[tier].cost
        if sum(spent.values()) != cost:  # e.g. a double click: the first one already took the cats
            await self.show(interaction)
            return
        owned = {cat.name for cat in self.inventory.collection(self.user.id)}
        won = self.roll(tier)
        try:
            # first, so a missing picture fails before saving
            embed, image = custom_cat_embed(won, self.assets_dir)
        except FileNotFoundError:
            log.warning("Trade-up rolled %s but assets/%s is missing", won["name"], won["photo"])
            await self.show(interaction, "⚠️ Something went wrong, so nothing was traded. Try again!")
            return
        try:
            footer = save_with_footer(self.inventory, self.user.id, lambda: self.inventory.trade_up(
                self.user.id, spent, won["name"], won["tier"]))
        except NotEnoughSpares:  # e.g. they traded these cats in another panel
            await self.show(interaction, "⚠️ Your spare cats have changed, so nothing was traded.")
            return
        self.chosen.clear()
        self.current = None
        log.info("%s (%s) traded up %s for %s", self.user.display_name, self.user.id,
                 ", ".join(f"{name} ×{count}" for name, count in spent.items()), won["name"])

        # The trade is saved by now, so a problem showing the spin can't lose anyone's cats
        self.last_interaction = interaction
        try:
            await self.spin(interaction, tier, won, owned)
            await interaction.edit_original_response(embed=self.refresh(f"🎉 You got **{won['name']}**!"), view=self)
        except discord.HTTPException:
            log.warning("Couldn't show the trade-up spin", exc_info=True)
        embed.set_footer(text=footer)
        await interaction.followup.send(f"⬆️ {self.user.mention} traded up {cost} {tier} cats!", embed=embed, file=image)

    async def spin(self, interaction: discord.Interaction, tier: str, won: CustomCat, owned: set[str]) -> None:
        """Show cats going by, like opening a CS2 case, and stop on the one they got."""
        reel = build_reel(won["name"], lambda: shown_name(roll_trade_up(tier), owned | {won["name"]}))
        started = False
        async for frame in spin_frames(reel, "🎰 Trading up...", TIERS[TRADE_UPS[tier].reward_tier][1]):
            if started:
                await interaction.edit_original_response(embed=frame)
            else:
                await interaction.response.edit_message(embed=frame, view=None)
                started = True


class TradeUps(commands.Cog):
    """Trading duplicate cats for rarer ones."""

    def __init__(self, inventory: Inventory, *, assets_dir: Path = ASSETS_DIR,
                 roll: Callable[[str], CustomCat] = roll_trade_up) -> None:
        self.inventory = inventory
        self.assets_dir = assets_dir
        self.roll = roll

    @app_commands.command(name="cattradeup", description="Trade duplicate cats for a random cat from the next tier up.")
    async def cat_trade_up(self, interaction: discord.Interaction) -> None:
        """Opens the trade-up panel, which only the caller can see.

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
        panel = TradeUpPanel(self.inventory, interaction, assets_dir=self.assets_dir, roll=self.roll)
        await interaction.response.send_message(embed=panel.refresh(), view=panel, ephemeral=True)
