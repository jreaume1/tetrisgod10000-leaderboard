"""How cat messages look in Discord."""
import random
from collections.abc import Collection
from datetime import datetime
from pathlib import Path

import discord

from tetrisbot.cats.catalog import CUSTOM_CAT_PLAYER_NAME, SHOP_CATS, SPECIAL_CATS, TIER_ORDER, TIERS, CustomCat
from tetrisbot.cats.inventory import FoundCat, LeaderboardEntry
from tetrisbot.cats.rolls import CAT_CHANCES, ROLLABLE_NAMES

FIELD_LIMIT = 1024  # Discord's maximum characters per embed field


def custom_cat_embed(cat: CustomCat, assets_dir: Path) -> tuple[discord.Embed, discord.File]:
    """The message and attached picture for a custom cat. Raises FileNotFoundError if the picture is missing."""
    image = discord.File(assets_dir / cat["photo"], filename=cat["photo"])
    label, color = TIERS[cat["tier"]]
    if "credit" in cat:
        label += f"\n-# Photo: {cat['credit']}"
    embed = discord.Embed(title=f"**{cat['title']}**", description=label, color=color)
    embed.set_image(url=f"attachment://{cat['photo']}")
    embed.add_field(name="Fun fact:", value=random.choice(cat["facts"]), inline=False)
    return embed, image


def breed_cat_embed(breed: str, image_url: str | None, fact: str | None = None,
                    tier: str = "common") -> discord.Embed:
    """The message for a cat without its own picture: normally a breed from TheCatAPI."""
    label, color = TIERS.get(tier, TIERS["common"])
    embed = discord.Embed(title=f"**Your cat: {breed}**", description=label, color=color)
    if image_url:
        embed.set_image(url=image_url)
    else:
        embed.add_field(name="Picture:", value="Couldn't get a picture of this breed right now.", inline=False)
    if fact:
        embed.add_field(name="Cat fun fact:", value=fact, inline=False)
    return embed


def collection_footer(count: int, climbed_to: int | None = None, total: int | None = None) -> str:
    """Footer for a new cat saying whether this cat is new to the user's collection (and, if it is,
    how many different cats they now have), and their new leaderboard place if this cat moved them up."""
    text = "You added a new cat to your collection!" if count == 1 else f"You now have {count} of this cat"
    if count == 1 and total is not None:
        text += f"\n🐱 You now have {total} cat{'s' if total != 1 else ''}!"
    if climbed_to is not None:
        text += f"\n📈 You climbed to #{climbed_to} on the cat leaderboard!"
    return text


def found_text(count: int, first_found: datetime) -> str:
    """'You have 2, first found on <date>' for /inspectcat. The date shows in each reader's own format."""
    return f"You have {count}, first found on {discord.utils.format_dt(first_found, 'D')}"


def split_field(lines: list[str], limit: int = FIELD_LIMIT) -> list[str]:
    """Split lines into chunks that each fit in one embed field."""
    chunks: list[str] = []
    current: list[str] = []
    for line in lines:
        if current and len("\n".join([*current, line])) > limit:
            chunks.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        chunks.append("\n".join(current))
    return chunks


def special_cats_to_get(owned: Collection[str]) -> list[str]:
    """One line for each special cat they don't have but can still get. Limited edition ones aren't listed."""
    return [f"{NOT_CAUGHT_MARK} {name}: {cat['how_to_get']}" for name, cat in SPECIAL_CATS.items()
            if "how_to_get" in cat and name not in owned]


def inventory_embed(display_name: str, cats: list[FoundCat]) -> discord.Embed:
    """A user's whole collection, one field per tier (split into "(cont.)" fields when long).

    Special and shop cats can't be rolled, so they're a bonus on top of the famous cats count. The special cats they
    can still get are listed too, with how to get them.
    """
    custom_found = sum(1 for cat in cats if cat.name in ROLLABLE_NAMES)
    special_found = sum(1 for cat in cats if cat.tier in ("special", "shop"))
    description = f"{CUSTOM_CAT_PLAYER_NAME.capitalize()} cats found: **{custom_found}/{len(ROLLABLE_NAMES)}**"
    if special_found:
        description += f" (+{special_found} bonus)"
    embed = discord.Embed(title=f"{display_name}'s cats", description=description,
                          color=discord.Color.blurple())
    for tier in TIER_ORDER:
        lines = [f"{cat.name} ×{cat.count}" for cat in cats if cat.tier == tier]
        if tier == "special":
            lines += special_cats_to_get({cat.name for cat in cats})
        label, _ = TIERS[tier]
        for i, chunk in enumerate(split_field(lines)):
            embed.add_field(name=label if i == 0 else f"{label} (cont.)", value=chunk, inline=False)
    return embed


HIDDEN_CAT_TEXT = "???"
CAUGHT_MARK, NOT_CAUGHT_MARK = "✅", "❌"


def catalog_embed(display_name: str, owned: set[str], breeds: frozenset[str] | None,
                  only_missing: bool = False) -> discord.Embed:
    """Every findable cat with whether someone has found it: custom cats by tier (rarest first), then breeds A-Z.

    Special cats come first, as a bonus outside the famous cats count (they're given, not found). The ones they don't
    have are only listed if they can still get them, so no limited edition ones. Shop cats are next, also a bonus. With `only_missing`,
    just the cats they haven't found yet, so no special or shop cats. Hidden cats show as "???" until found. `breeds` is None if TheCatAPI couldn't be reached.
    """
    custom = [cat for cat, _ in sorted(CAT_CHANCES, key=lambda item: (item[1], item[0]["name"].lower()))]
    all_breeds = sorted(breeds or (), key=str.lower)
    shop_names = [cat["name"] for cat in SHOP_CATS]
    missing_custom = [cat for cat in custom if cat["name"] not in owned]
    missing_breeds = [breed for breed in all_breeds if breed not in owned]

    if only_missing:
        total_missing = len(missing_custom) + len(missing_breeds)
        title = f"{display_name}'s missing cats"
        summary = f"**{total_missing} cat{'s' if total_missing != 1 else ''} missing**: " \
                  f"{len(missing_custom)} of {len(ROLLABLE_NAMES)} {CUSTOM_CAT_PLAYER_NAME} cats"
        summary += f" and {len(missing_breeds)} of {len(all_breeds)} common breeds" if breeds is not None \
            else " (couldn't count the common breeds right now)"
    else:
        caught_custom = len(custom) - len(missing_custom)
        caught_breeds = len(all_breeds) - len(missing_breeds)
        title = f"{display_name}'s cat catalog"
        summary = f"**{caught_custom}/{len(custom)}** {CUSTOM_CAT_PLAYER_NAME} cats"
        special_count = sum(name in owned for name in [*SPECIAL_CATS, *shop_names])
        if special_count:
            summary += f" (+{special_count} bonus)"
        summary += f" and **{caught_breeds}/{len(all_breeds)}** common breeds found" if breeds is not None \
            else " found (couldn't get the common breeds right now)"
    embed = discord.Embed(title=title, description=summary, color=discord.Color.blurple())

    def add_tier(tier: str, names: list[str], hidden: frozenset[str] = frozenset()) -> None:
        """One field per tier (split into "(cont.)" fields when long). Hidden cats show as "???" until found."""
        def shown(name: str) -> str:
            return HIDDEN_CAT_TEXT if name in hidden and name not in owned else name
        if only_missing:
            lines = [shown(name) for name in names if name not in owned]
            heading = f"{len(lines)}"
        else:
            lines = [f"{CAUGHT_MARK if name in owned else NOT_CAUGHT_MARK} {shown(name)}" for name in names]
            heading = f"{sum(name in owned for name in names)}/{len(names)}"
        label, _ = TIERS[tier]
        for i, chunk in enumerate(split_field(lines)):
            embed.add_field(name=f"{label} ({heading})" if i == 0 else f"{label} (cont.)", value=chunk, inline=False)

    special_owned = [name for name in SPECIAL_CATS if name in owned]
    if not only_missing:
        label, _ = TIERS["special"]
        to_get = special_cats_to_get(owned)
        embed.add_field(name=f"{label} ({len(special_owned)}/{len(special_owned) + len(to_get)})", inline=False,
                        value="\n".join([f"{CAUGHT_MARK} {name}" for name in special_owned] + to_get))
        add_tier("shop", shop_names)
    for tier in TIER_ORDER:
        if tier not in ("special", "shop", "common"):
            in_tier = [cat for cat in custom if cat["tier"] == tier]
            # Hidden cats go after the named ones, so their place doesn't give them away
            add_tier(tier, [cat["name"] for cat in in_tier if not cat.get("hidden")]
                     + [cat["name"] for cat in in_tier if cat.get("hidden")],
                     frozenset(cat["name"] for cat in in_tier if cat.get("hidden")))
    if breeds is None:
        embed.add_field(name=TIERS["common"][0], value="Couldn't get the breed list right now.", inline=False)
    else:
        add_tier("common", all_breeds)
    return embed


LEADERBOARD_SIZE = 10
MEDALS = ["🥇", "🥈", "🥉"]


def leaderboard_page_count(entry_count: int) -> int:
    """How many pages of LEADERBOARD_SIZE the leaderboard fills; an empty board still has one page."""
    return max(1, -(-entry_count // LEADERBOARD_SIZE))


def leaderboard_embed(entries: list[LeaderboardEntry], viewer_id: int, page: int = 1) -> discord.Embed:
    """One page of collectors, with the viewer's own rank in the footer if they're not on it."""
    def plural(n: int, word: str) -> str:
        return f"{n} {word}{'s' if n != 1 else ''}"

    rows = [(entry.user_id, f"**{entry.different}** cat{'s' if entry.different != 1 else ''}, "
                            f"used /catfact {plural(entry.caught, 'time')}", plural(entry.different, "cat"))
            for entry in entries]
    return _board_embed("🏆 Cat leaderboard", rows, viewer_id, page, "You haven't found any cats yet. Try /catfact!")


def points_leaderboard_embed(entries: list[tuple[int, int]], viewer_id: int, page: int = 1) -> discord.Embed:
    """One page of /catpointleaderboard. `entries` is (user ID, points), most points first."""
    rows = [(user_id, f"**{points:,}** point{'s' if points != 1 else ''}",
             f"{points:,} point{'s' if points != 1 else ''}") for user_id, points in entries]
    return _board_embed("💰 Cat point leaderboard", rows, viewer_id, page,
                        "You don't have any points yet. Try /catfact or /sellcats!")


def _board_embed(title: str, rows: list[tuple[int, str, str]], viewer_id: int, page: int,
                 not_ranked: str) -> discord.Embed:
    """One page of a leaderboard. Each row is (user ID, their line, their score for "You're #12 with ...").

    `not_ranked` is the footer for a viewer who isn't on the board at all.
    """
    first = (page - 1) * LEADERBOARD_SIZE
    lines = []
    for place, (user_id, text, _) in enumerate(rows[first:first + LEADERBOARD_SIZE], start=first + 1):
        marker = MEDALS[place - 1] if place <= len(MEDALS) else f"{place}."
        lines.append(f"{marker} <@{user_id}>: {text}")
    embed = discord.Embed(title=title, description="\n".join(lines), color=discord.Color.gold())
    footer = []
    pages = leaderboard_page_count(len(rows))
    if pages > 1:
        footer.append(f"Page {page} of {pages}")
    viewer_place = next((place for place, row in enumerate(rows, start=1) if row[0] == viewer_id), None)
    if viewer_place is None:
        footer.append(not_ranked)
    elif not first < viewer_place <= first + LEADERBOARD_SIZE:
        footer.append(f"You're #{viewer_place} with {rows[viewer_place - 1][2]}")
    if footer:
        embed.set_footer(text=" · ".join(footer))
    return embed
