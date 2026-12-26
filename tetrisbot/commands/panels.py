"""The parts /cattradeup, /sellcats, /catshop and /cattrade share: private messages with buttons and menus."""
from collections.abc import Mapping
from pathlib import Path

import discord

from tetrisbot.cats.inventory import Inventory
from tetrisbot.config import ASSETS_DIR

MENU_LIMIT = 25  # the most options Discord allows in a menu
PANEL_TIMEOUT = 600  # seconds without a click before the panel closes (Discord stops edits after 15 minutes)


class CatPanel(discord.ui.View):
    """A message with buttons that only the person who opened it can see.

    Use interaction.channel.send to show everyone what they did. interaction.followup would be a reply to the panel,
    and because nobody else can see that, it says "Original message was deleted" to them.
    """

    closed_text = "This panel has closed. Use the command again to open a new one."

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, *, assets_dir: Path = ASSETS_DIR) -> None:
        super().__init__(timeout=PANEL_TIMEOUT)
        self.inventory = inventory
        self.user = interaction.user
        self.last_interaction = interaction  # the newest one, for editing the panel when it times out
        self.assets_dir = assets_dir

    def refresh(self, note: str = "") -> discord.Embed:
        """Read their cats again, update the buttons to match, and return the panel's message."""
        raise NotImplementedError

    async def show(self, interaction: discord.Interaction, note: str = "") -> None:
        """Update the panel in reply to a click."""
        self.last_interaction = interaction
        await interaction.response.edit_message(embed=self.refresh(note), view=self)

    async def on_timeout(self) -> None:
        """Take the buttons away, since they've stopped working."""
        try:
            await self.last_interaction.edit_original_response(
                content=self.closed_text, embed=None, view=None, attachments=[])
        except discord.HTTPException:
            pass  # they dismissed it, or it's too old to edit


class AmountForm(discord.ui.Modal, title="How many?"):
    """Asks for a number and hands it to the panel that opened it."""
    amount = discord.ui.Label(text="How many cats", component=discord.ui.TextInput(placeholder="e.g. 5", max_length=5))

    def __init__(self, panel: "AmountPanel") -> None:
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.panel.set_amount(interaction, self.amount.component.value)


class TierButton(discord.ui.Button["AmountPanel"]):
    """Switches the panel to another tier's cats."""

    def __init__(self, tier: str, label: str) -> None:
        super().__init__(label=label, row=0)
        self.tier = tier

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.tier = self.tier
        self.view.pick([])
        await self.view.show(interaction)


class CatPicker(discord.ui.Select["AmountPanel"]):
    """Chooses cats from the open tier."""

    def __init__(self) -> None:
        super().__init__(row=1)

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.pick(self.values)
        await self.view.show(interaction)


class TakeOutPicker(discord.ui.Select["AmountPanel"]):
    """Lists the cats that are in; picking one takes it out again."""

    def __init__(self) -> None:
        super().__init__(row=3, placeholder="Take a cat out")

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.take_out_cat(self.values[0])
        await self.view.show(interaction)


class AmountPanel(CatPanel):
    """A panel for putting in cats one at a time, with a chosen amount of each."""

    def __init__(self, inventory: Inventory, interaction: discord.Interaction, tier_labels: Mapping[str, str], *,
                 assets_dir: Path = ASSETS_DIR) -> None:
        super().__init__(inventory, interaction, assets_dir=assets_dir)
        self.tier = next(iter(tier_labels))
        self.current: str | None = None  # the cat the amount buttons change
        self.page = 0
        self.note = ""  # something to tell them the next time the panel updates
        self.tier_buttons = [TierButton(tier, label) for tier, label in tier_labels.items()]
        for button in self.tier_buttons:
            self.add_item(button)
        self.picker = CatPicker()
        self.take_out_picker = TakeOutPicker()

    @property
    def chosen(self) -> dict[str, int]:
        """What's in: cat -> how many."""
        raise NotImplementedError

    def most(self, name: str) -> int:
        """The most of this cat that could be in right now."""
        raise NotImplementedError

    def store(self, name: str, count: int) -> None:
        """Save a new amount, which is never more than `most` allows."""
        raise NotImplementedError

    def describe(self, name: str, count: int) -> str:
        """The small text under a cat in the menu."""
        raise NotImplementedError

    def pick(self, names: list[str]) -> None:
        """Open a cat from the menu and put one in, or go back to no cat when switching tiers."""
        self.current = names[0] if names else None
        if self.current is None:
            self.page = 0
        elif self.current not in self.chosen:
            self.put(self.current, 1)

    def put(self, name: str, count: int) -> None:
        """Set how many of a cat are in, at most as many as there can be."""
        count = max(0, min(count, self.most(name)))
        if count != self.chosen.get(name, 0):
            self.store(name, count)

    def take_out_cat(self, name: str) -> None:
        """Take every copy of a cat out. It stays the open cat, so +1 puts one back."""
        count = self.chosen.get(name, 0)
        self.put(name, 0)
        self.current = name
        if count:
            self.note = f"Took out {name} ×{count}. Press +1 to put one back."

    async def set_amount(self, interaction: discord.Interaction, text: str) -> None:
        """Put in exactly this many of the open cat (what they typed in the form)."""
        text = text.strip()
        if not text.isdecimal():
            self.note = "⚠️ Type a whole number, like 5."
        elif self.current:
            most = self.most(self.current)
            if int(text) > most:
                self.note = f"⚠️ You can put in {most} {self.current} at most, so that's how many are in now."
            self.put(self.current, int(text))
        await self.show(interaction)

    def update_controls(self, in_tier: Mapping[str, int]) -> None:
        """Update the shared buttons and menus. `in_tier` is the open tier's cats: cat -> how many they could use."""
        for button in self.tier_buttons:
            button.style = discord.ButtonStyle.primary if button.tier == self.tier else discord.ButtonStyle.secondary
        pages = max(1, -(-len(in_tier) // MENU_LIMIT))
        self.page = min(self.page, pages - 1)
        on_page = list(in_tier.items())[self.page * MENU_LIMIT:(self.page + 1) * MENU_LIMIT]
        self.previous_page.disabled = self.page == 0
        self.next_page.disabled = self.page >= pages - 1

        self.remove_item(self.picker)
        if on_page:  # Discord doesn't allow an empty menu
            self.picker.options = [
                discord.SelectOption(label=name, description=self.describe(name, count), default=name == self.current)
                for name, count in on_page]
            self.picker.placeholder = (f"Put in {'an' if self.tier[0] in 'aeiou' else 'a'} {self.tier} cat"
                                       + (f" (page {self.page + 1} of {pages})" if pages > 1 else ""))
            self.add_item(self.picker)
        self.remove_item(self.take_out_picker)
        fits = len(self.chosen) <= MENU_LIMIT
        can_take_out = list(self.chosen) if fits else [name for name, _ in on_page if name in self.chosen]
        if can_take_out:
            self.take_out_picker.options = [
                discord.SelectOption(label=name, description=f"{self.chosen[name]} in") for name in can_take_out]
            self.take_out_picker.placeholder = "Take a cat out" + ("" if fits else " (from this page)")
            self.add_item(self.take_out_picker)

        now, most = (self.chosen.get(self.current, 0), self.most(self.current)) if self.current else (0, 0)
        self.one_less.disabled = now == 0
        self.one_more.disabled = self.all_of_them.disabled = now >= most
        self.type_amount.disabled = most == 0
        self.clear.disabled = not self.chosen

    def take_note(self, note: str) -> str:
        """The note to show this time: the given one, or else the one that was saved up."""
        note, self.note = note or self.note, ""
        return note

    @discord.ui.button(label="−1", row=2)
    async def one_less(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if self.current:
            self.put(self.current, self.chosen.get(self.current, 0) - 1)
        await self.show(interaction)

    @discord.ui.button(label="+1", row=2)
    async def one_more(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if self.current:
            self.put(self.current, self.chosen.get(self.current, 0) + 1)
        await self.show(interaction)

    @discord.ui.button(label="Max", row=2)
    async def all_of_them(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if self.current:
            self.put(self.current, self.most(self.current))
        await self.show(interaction)

    @discord.ui.button(label="Type a number", row=2)
    async def type_amount(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.send_modal(AmountForm(self))

    @discord.ui.button(label="◀", row=4)
    async def previous_page(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.page = max(0, self.page - 1)
        await self.show(interaction)

    @discord.ui.button(label="▶", row=4)
    async def next_page(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.page += 1
        await self.show(interaction)

    @discord.ui.button(label="Take everything out", style=discord.ButtonStyle.danger, row=4)
    async def clear(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        for name in list(self.chosen):
            self.put(name, 0)
        self.current = None
        await self.show(interaction)
