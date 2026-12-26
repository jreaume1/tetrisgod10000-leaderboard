"""/catfact, /catinventory, /inspectcat, /catalog, /catleaderboard and /givecat."""
import asyncio
import logging
import random
from collections.abc import Callable
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME, SPECIAL_CATS, TIER_USES_NEEDED, TIERS, CustomCat
from tetrisbot.cats.catapi import CatAPI, CatAPIError
from tetrisbot.cats.christmas import CHRISTMAS_CAT, is_christmas
from tetrisbot.cats.embeds import (
    HIDDEN_CAT_TEXT,
    add_points_field,
    breed_cat_embed,
    catalog_embed,
    catalog_pages,
    collection_footer,
    custom_cat_embed,
    found_text,
    inventory_embed,
    leaderboard_embed,
    leaderboard_page_count,
    wait_until,
)
from tetrisbot.cats.inventory import Inventory
from tetrisbot.cats.panel_embeds import shown_name, tier_emoji
from tetrisbot.cats.points import (
    CATFACT_COST,
    CATFACT_DOUBLES_EVERY,
    CATFACT_POINTS,
    cat_day,
    catfact_cost,
    next_cat_day,
)
from tetrisbot.cats.rolls import roll_custom_cat, unlocked
from tetrisbot.checks import WRONG_CHANNEL, can_give_cats, in_bot_channel
from tetrisbot.commands.spin import build_reel, spin_frames
from tetrisbot.config import ASSETS_DIR

log = logging.getLogger(__name__)

AUTOCOMPLETE_LIMIT = 25  # the most suggestions Discord shows
BREED_LOOKUP_TIMEOUT = 2  # seconds; Discord wants a reply within 3
CATFACT_COOLDOWN = 90  # seconds between uses of /catfact, per person
LOOKUP_COOLDOWN = 30  # seconds between uses of /catinventory and /catalog, per person


def save_with_footer(inventory: Inventory, user_id: int, save: Callable[[], int]) -> str:
    """Run `save`, which adds a cat and returns how many of it they have, and return the cat's footer.

    The footer says if the cat moved them up the leaderboard.
    """
    old_rank = inventory.rank(user_id)
    count = save()
    new_rank = inventory.rank(user_id)
    # Someone catching their first cat joins at the bottom, which isn't a climb
    climbed = old_rank is not None and new_rank is not None and new_rank < old_rank
    return collection_footer(count, new_rank if climbed else None, total=inventory.different_count(user_id))


def catfact_cooldown(interaction: discord.Interaction) -> app_commands.Cooldown | None:
    """The wait between uses of /catfact. There's none for someone who can't afford it, so they can get points and retry."""
    inventory, today = interaction.client.inventory, cat_day(interaction.created_at)
    cost = catfact_cost(inventory.catfacts_today(interaction.user.id, today))
    points = inventory.wallet(interaction.user.id, today).points
    return app_commands.Cooldown(1, CATFACT_COOLDOWN) if points >= cost else None


class Cats(commands.Cog):
    """Cat facts and everyone's cat collections."""

    def __init__(self, inventory: Inventory, cat_api: CatAPI, *, assets_dir: Path = ASSETS_DIR,
                 roll: Callable[[], CustomCat | None] = roll_custom_cat) -> None:
        self.inventory = inventory
        self.cat_api = cat_api
        self.assets_dir = assets_dir
        self.roll = roll

    @app_commands.command(name="catfact", description=f"Sends a random cat in the bot channel. Costs {CATFACT_COST} points, "
                                                      f"more after {CATFACT_DOUBLES_EVERY} in a day. :D")
    @app_commands.checks.dynamic_cooldown(catfact_cooldown)
    async def catfact(self, interaction: discord.Interaction) -> None:
        """Sends a message with a random cat breed in the bot channel.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        now = interaction.created_at
        paid = self.inventory.pay_for_catfact(interaction.user.id, cat_day(now))
        if paid is None:
            cost = catfact_cost(self.inventory.catfacts_today(interaction.user.id, cat_day(now)))
            points = self.inventory.wallet(interaction.user.id, cat_day(now)).points
            wait = f", or wait until it's back to {CATFACT_COST} in {wait_until(next_cat_day(now), now)}"
            await interaction.response.send_message(
                f"🚫 /catfact costs **{cost:,}** points and you have **{points:,}**. "
                f"Get more with /meow, /dailycatpoints or /sellcats{wait if cost > CATFACT_COST else ''}.", ephemeral=True)
            return
        await interaction.response.defer()  # TheCatAPI can take a moment
        await self.send_random_cat(interaction, paid)
        if is_christmas(interaction.created_at):
            await self.give_christmas_cat(interaction)

    async def send_random_cat(self, interaction: discord.Interaction, paid: int) -> None:
        """Roll a cat for /catfact, save it and show it. If there's no cat, they get back the points they paid."""
        now = interaction.created_at

        def add_points(embed: discord.Embed, tier: str) -> discord.Embed:
            """Give the points every /catfact earns, more for rarer tiers, and show them with their new total
            and any bonus for how many times they've used it, now that this cat is saved. Also says if the price went up."""
            points = random.randint(*CATFACT_POINTS[tier])
            self.inventory.give_points(interaction.user.id, points)
            bonuses = self.inventory.claim_catfact_bonuses(interaction.user.id)  # before the total, so it counts them
            total = self.inventory.wallet(interaction.user.id, cat_day(now)).points
            add_points_field(embed, points, total)
            if bonuses:
                log.info("%s (%s) got a /catfact bonus: %s", interaction.user.display_name, interaction.user.id,
                         ", ".join(f"{points} points for {uses} uses" for uses, points in bonuses))
                embed.add_field(name="/catfact bonus:", inline=False, value="\n".join(
                    f"{uses:,} uses: **+{points:,} points**" for uses, points in bonuses))
            uses = self.inventory.catfact_uses(interaction.user.id)
            for new_tier in (new_tier for new_tier, needed in TIER_USES_NEEDED.items() if uses == needed):
                embed.add_field(name=f"🔓 {new_tier.capitalize()} cats unlocked!", inline=False,
                                value=f"You've used /catfact {uses:,} times, so you can get them from now on.")
            used = self.inventory.catfacts_today(interaction.user.id, cat_day(now))
            if used % CATFACT_DOUBLES_EVERY == 0:
                embed.add_field(name=f"💸 That's {used} /catfacts today!", inline=False, value=(
                    f"The next ones cost **{catfact_cost(used):,} points** each. "
                    f"It's back to {CATFACT_COST} in {wait_until(next_cat_day(now), now)}."))
            return embed

        custom_cat = unlocked(self.roll(), self.inventory.catfact_uses(interaction.user.id))
        if custom_cat:
            try:
                embed, image = custom_cat_embed(custom_cat, self.assets_dir)
            except FileNotFoundError:
                # The custom cat's picture is missing, so fall through to a normal cat
                log.warning("Rolled %s but assets/%s is missing",
                            custom_cat["name"], custom_cat["photo"])
            else:
                embed.set_footer(text=self.record_catch(
                    interaction.user.id, custom_cat["name"], custom_cat["tier"]))
                await self.spin(interaction, custom_cat["name"], custom_cat["tier"])
                await interaction.edit_original_response(embed=add_points(embed, custom_cat["tier"]), attachments=[image])
                return

        try:
            cat = await self.cat_api.random_cat()
        except CatAPIError as err:
            self.inventory.refund_catfact(interaction.user.id, cat_day(now), paid)
            await interaction.followup.send(f"Sorry, I wasn't able to fetch a cat: {err} :( "
                                            f"You got your {paid:,} points back.")
            return
        embed = breed_cat_embed(cat.breed, cat.image_url, cat.fact)
        embed.set_footer(text=self.record_catch(interaction.user.id, cat.breed, "common"))
        await self.spin(interaction, cat.breed, "common")
        await interaction.edit_original_response(embed=add_points(embed, "common"))

    async def spin(self, interaction: discord.Interaction, name: str, tier: str) -> None:
        """Show cats going by, at their real /catfact odds, before revealing the one they got.

        Their cat is already saved, so a problem here can't lose it.
        """
        try:
            breeds = await asyncio.wait_for(self.cat_api.catchable_breeds(), BREED_LOOKUP_TIMEOUT)
        except TimeoutError:
            breeds = None
        commons = sorted(breeds) if breeds else [HIDDEN_CAT_TEXT]
        owned = {cat.name for cat in self.inventory.collection(interaction.user.id)}
        uses = self.inventory.catfact_uses(interaction.user.id)

        def passing_cat() -> str:
            cat = unlocked(roll_custom_cat(), uses)
            if cat is None:
                return f"{tier_emoji('common')} {random.choice(commons)}"
            return f"{tier_emoji(cat['tier'])} {shown_name(cat, owned)}"

        reel = build_reel(f"{tier_emoji(tier)} {name}", passing_cat)
        try:
            async for frame in spin_frames(reel, "🎰 Rolling for a cat...", discord.Color.blurple(), TIERS[tier][1]):
                await interaction.edit_original_response(embed=frame)
        except discord.HTTPException:
            log.warning("Couldn't show the /catfact spin", exc_info=True)

    async def give_christmas_cat(self, interaction: discord.Interaction) -> None:
        """Give the user the Christmas cat, unless they already have it."""
        if self.inventory.has(interaction.user.id, CHRISTMAS_CAT["name"]):
            return
        try:
            embed, image = custom_cat_embed(CHRISTMAS_CAT, self.assets_dir)
        except FileNotFoundError:
            log.warning("Can't give %s: assets/%s is missing", CHRISTMAS_CAT["name"], CHRISTMAS_CAT["photo"])
            return
        self.inventory.record(interaction.user.id, CHRISTMAS_CAT["name"], CHRISTMAS_CAT["tier"])
        embed.set_footer(text=CHRISTMAS_CAT["gift_footer"])
        await interaction.followup.send(f"🎁 Merry Christmas {interaction.user.mention}! You got a free cat!",
                                        embed=embed, file=image)

    def found_by(self, user: discord.abc.User) -> set[str]:
        """The names of every cat someone has."""
        return {cat.name for cat in self.inventory.collection(user.id)}

    def record_catch(self, user_id: int, cat_name: str, tier: str) -> str:
        """Save a /catfact cat and return its footer, which says if it moved them up the leaderboard."""
        return save_with_footer(self.inventory, user_id, lambda: self.inventory.record(user_id, cat_name, tier))

    @app_commands.command(name="catinventory", description="Shows the cats someone has collected from /catfact.")
    @app_commands.checks.cooldown(1, LOOKUP_COOLDOWN)
    async def inventory(self, interaction: discord.Interaction, user: discord.Member | None = None) -> None:
        """Shows a user's cat collection.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member | None
            whose collection to show. If not set, shows the caller's own.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        target_user = user or interaction.user
        cats = self.inventory.collection(target_user.id)
        if not cats:
            await interaction.response.send_message(f"{target_user.display_name} hasn't found any cats yet. Try /catfact!")
            return
        await interaction.response.send_message(embed=inventory_embed(
            target_user.display_name, cats, self.found_by(interaction.user)))

    @app_commands.command(name="inspectcat", description="Shows the picture of a cat from your collection.")
    async def inspect_cat(self, interaction: discord.Interaction, cat: str) -> None:
        """Shows one of the user's cats with its picture or GIF.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        cat: str
            which of your cats to inspect.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        # Match the user's own cats whatever the capitals ("pingus" finds Pingus)
        owned = {found_cat.name.lower(
        ): found_cat.name for found_cat in self.inventory.collection(interaction.user.id)}
        cat = owned.get(cat.lower(), cat)
        found = self.inventory.find(interaction.user.id, cat)
        if found is None:
            real_name = await self.real_cat_name(cat)
            if real_name is None:
                await interaction.response.send_message(f"{cat} doesn't exist. Pick a cat from the list!", ephemeral=True)
            else:
                await interaction.response.send_message(
                    f"You haven't found {real_name} yet. Try /catfact!", ephemeral=True)
            return
        collection_text = found_text(found.count, found.first_found)

        # Custom cats: their own picture or GIF from assets/
        custom_cat = CUSTOM_CAT_BY_NAME.get(cat)
        if custom_cat:
            try:
                embed, image = custom_cat_embed(custom_cat, self.assets_dir)
            except FileNotFoundError:
                await interaction.response.send_message(f"{cat}'s picture is missing right now. Sorry!", ephemeral=True)
                return
            embed.add_field(name="Your collection:",
                            value=collection_text, inline=False)
            await interaction.response.send_message(embed=embed, file=image)
            return

        # Normal breeds: a picture of that breed from TheCatAPI
        await interaction.response.defer()
        embed = breed_cat_embed(cat, await self.cat_api.breed_image(cat), tier=found.tier)
        embed.add_field(name="Your collection:",
                        value=collection_text, inline=False)
        await interaction.followup.send(embed=embed)

    async def real_cat_name(self, name: str) -> str | None:
        """The proper name of a custom cat or breed, or None if no cat is called that.

        If TheCatAPI can't be reached in time, the name is assumed to be real.
        """
        for known in CUSTOM_CAT_BY_NAME:
            if known.lower() == name.lower():
                return known
        try:
            breeds = await asyncio.wait_for(self.cat_api.breed_names(), BREED_LOOKUP_TIMEOUT)
        except TimeoutError:
            breeds = None
        if breeds is None:
            return name
        return next((breed for breed in breeds if breed.lower() == name.lower()), None)

    @inspect_cat.autocomplete("cat")
    async def inspect_cat_autocomplete(self, interaction: discord.Interaction,
                                       current: str) -> list[app_commands.Choice[str]]:
        """Suggest cats from the user's own collection, rarest first."""
        names = [cat.name for cat in self.inventory.collection(interaction.user.id)
                 if current.lower() in cat.name.lower()]
        return [app_commands.Choice(name=name, value=name) for name in names[:AUTOCOMPLETE_LIMIT]]

    @app_commands.command(name="catalog", description="Shows every cat and which ones someone has found.")
    @app_commands.checks.cooldown(1, LOOKUP_COOLDOWN)
    async def catalog(self, interaction: discord.Interaction, only_missing: bool,
                      user: discord.Member | None = None, page: app_commands.Range[int, 1, None] = 1) -> None:
        """Lists every findable custom cat and breed, marked found or not.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        only_missing: bool
            True lists only the cats they haven't found yet. False lists every cat.
        user: discord.Member | None
            whose catalog to show. If not set, shows the caller's own.
        page: int
            which page to show, if there are too many cats for one message. If not set, shows the first.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        target_user = user or interaction.user
        # TheCatAPI's breed list can take a moment the first time
        await interaction.response.defer()
        embed = catalog_embed(target_user.display_name, self.found_by(target_user), await self.cat_api.catchable_breeds(),
                              only_missing, self.found_by(interaction.user), self.inventory.catfact_uses(target_user.id))
        if only_missing and not embed.fields:
            await interaction.followup.send(f"{target_user.display_name} has found every cat! 🎉")
            return
        pages = catalog_pages(embed, only_missing)
        if page > len(pages):
            await interaction.followup.send(f"This catalog only has {len(pages)} page{'s' if len(pages) != 1 else ''}.")
            return
        await interaction.followup.send(embed=pages[page - 1])

    @app_commands.command(name="catleaderboard", description="Shows who has found the most different cats.")
    async def leaderboard(self, interaction: discord.Interaction,
                          page: app_commands.Range[int, 1, None] = 1) -> None:
        """Ranks everyone by how rare their cats are; ties go to the most different cats, then to whoever was first.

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
        entries = self.inventory.leaderboard()
        if not entries:
            await interaction.response.send_message("Nobody has found any cats yet. Try /catfact!")
            return
        pages = leaderboard_page_count(len(entries))
        if page > pages:
            await interaction.response.send_message(
                f"The cat leaderboard only has {pages} page{'s' if pages != 1 else ''}.", ephemeral=True)
            return
        # Names show as mentions, but nobody on the board gets pinged
        await interaction.response.send_message(embed=leaderboard_embed(entries, interaction.user.id, page),
                                                allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(name="givecat", description="Give someone a special cat.")
    @app_commands.guild_only()
    # Hidden from everyone except admins; let the GIVE_CAT_ROLES see it in
    # Server Settings -> Integrations -> Tetrisbot10000 -> /givecat
    @app_commands.default_permissions(administrator=True)
    @app_commands.check(can_give_cats)
    @app_commands.choices(cat=[app_commands.Choice(name=name, value=name) for name in SPECIAL_CATS])
    async def give_cat(self, interaction: discord.Interaction, user: discord.Member,
                       cat: app_commands.Choice[str]) -> None:
        """Gives a user a special cat and announces it.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member
            who gets the cat.
        cat: app_commands.Choice[str]
            which special cat to give.
        """
        special_cat = SPECIAL_CATS[cat.value]
        if self.inventory.has(user.id, special_cat["name"]):
            await interaction.response.send_message(
                f"{user.display_name} already has {special_cat['name']}.", ephemeral=True)
            return
        # first, so a missing picture fails before saving
        embed, image = custom_cat_embed(special_cat, self.assets_dir)
        self.inventory.record(
            user.id, special_cat["name"], special_cat["tier"])
        embed.set_footer(text=special_cat.get(
            "gift_footer", "A special gift! 🎁"))
        await interaction.response.send_message(f"🎁 {user.mention} received a special cat!", embed=embed, file=image)
