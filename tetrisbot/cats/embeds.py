"""How cat messages look in Discord."""
import random
from collections.abc import Collection, Sequence
from datetime import datetime
from pathlib import Path

import discord

from tetrisbot.cats.catalog import (
    CUSTOM_CAT_BY_NAME,
    CUSTOM_CAT_PLAYER_NAME,
    SHOP_CATS,
    SPECIAL_CATS,
    TIER_ORDER,
    TIER_USES_NEEDED,
    TIERS,
    CustomCat,
)
from tetrisbot.cats.inventory import FoundCat, LeaderboardEntry
from tetrisbot.cats.points import wait_text
from tetrisbot.cats.rolls import CAT_CHANCES, ROLLABLE_NAMES

FIELD_LIMIT = 1024  # Discord's maximum characters per embed field
BLANK_HEADING = "\u200b"  # an invisible character, because Discord doesn't allow an empty field name
CONTINUED = " (cont.)"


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


def add_points_field(embed: discord.Embed, change: int, total: int) -> None:
    """Show how many points someone just got (or paid, if it's below 0) and how many they have now."""
    label = "Remaining balance" if change < 0 else "Total"
    embed.add_field(name="💰 Cat points:", value=f"**{change:+,} points** · {label}: **{total:,}**", inline=False)


def shopping_summary_embed(cats: Sequence[CustomCat], points: int, footer: str,
                           assets_dir: Path) -> tuple[discord.Embed, discord.File]:
    """Every shop cat someone bought in a row, priciest first, and the priciest one's picture for the corner.

    `points` is what they have left. Raises FileNotFoundError if the picture is missing.
    """
    by_price: dict[int, list[str]] = {}
    for cat in cats:
        by_price.setdefault(cat["price"], []).append(cat["name"])
    lines = [f"**{price:,} points{' each' if len(names) > 1 else ''}:** {', '.join(names)}"
             for price, names in sorted(by_price.items(), reverse=True)]
    photo = max(cats, key=lambda cat: cat["price"])["photo"]
    embed = discord.Embed(title="🛍️ Shopping summary", description="\n".join(lines), color=TIERS["shop"][1])
    embed.set_thumbnail(url=f"attachment://{photo}")
    add_points_field(embed, -sum(cat["price"] for cat in cats), points)
    embed.set_footer(text=footer)
    return embed, discord.File(assets_dir / photo, filename=photo)


def collection_footer(count: int, climbed_to: int | None = None, total: int | None = None, *, new: int = 1) -> str:
    """Footer for a new cat saying whether this cat is new to the user's collection (and, if it is,
    how many different cats they now have), and their new leaderboard place if this cat moved them up.

    `new` is how many new cats they got at once, for a shopping summary.
    """
    added = "a new cat" if new == 1 else f"{new} new cats"
    text = f"You added {added} to your collection!" if count == 1 else f"You now have {count} of this cat"
    if count == 1 and total is not None:
        text += f"\n🐱 You now have {total} cat{'s' if total != 1 else ''}!"
    if climbed_to is not None:
        text += f"\n📈 You climbed to #{climbed_to} on the cat leaderboard!"
    return text


def found_text(count: int, first_found: datetime) -> str:
    """'You have 2, first found on <date>' for /inspectcat. The date shows in each reader's own format."""
    return f"You have {count}, first found on {discord.utils.format_dt(first_found, 'D')}"


def wait_until(moment: datetime, now: datetime) -> str:
    """'**3 hours and 12 minutes** (at 12:00 AM)'. Discord shows the clock time in each person's own time zone."""
    return f"**{wait_text(moment - now)}** (at {discord.utils.format_dt(moment, 't')})"


def lock_text(have: int, needed: int, what: str = "catfacts") -> str:
    """' · 🔒 12/50 catfacts' until someone has enough to unlock something, then nothing."""
    return f" · 🔒 {have:,}/{needed:,} {what}" if have < needed else ""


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


HIDDEN_CAT_TEXT = "???"


def is_secret(name: str, seen: Collection[str]) -> bool:
    """True if this is a hidden cat that someone who has found the `seen` cats hasn't found."""
    cat = CUSTOM_CAT_BY_NAME.get(name)
    return cat is not None and cat.get("hidden", False) and name not in seen


def inventory_embed(display_name: str, cats: list[FoundCat], seen: Collection[str] | None = None) -> discord.Embed:
    """A user's whole collection, one field per tier (split into more fields with a blank heading when long).

    `seen` is every cat the person looking at it has, or None if it's their own. Hidden cats they haven't found
    show as "???", last in their tier so their place doesn't give them away.

    Special and shop cats can't be rolled, so they're a bonus on top of the famous cats count. The shop cats always
    have a field, even with none bought yet. Cats they don't have are only listed in /catalog.
    """
    custom_found = sum(1 for cat in cats if cat.name in ROLLABLE_NAMES)
    special_found = sum(1 for cat in cats if cat.tier in ("special", "shop"))
    description = f"{CUSTOM_CAT_PLAYER_NAME.capitalize()} cats found: **{custom_found}/{len(ROLLABLE_NAMES)}**"
    if special_found:
        description += f" (+{special_found} bonus)"
    embed = discord.Embed(title=f"{display_name}'s cats", description=description,
                          color=discord.Color.blurple())
    for tier in TIER_ORDER:
        in_tier = [(cat, seen is not None and is_secret(cat.name, seen)) for cat in cats if cat.tier == tier]
        lines = [f"{HIDDEN_CAT_TEXT if secret else cat.name} ×{cat.count}"
                 for cat, secret in sorted(in_tier, key=lambda item: item[1])]
        label, _ = TIERS[tier]
        if tier == "shop" and SHOP_CATS:
            label += f" ({len(lines)}/{len(SHOP_CATS)})"
            lines = lines or ["None yet. You can buy some in /catshop!"]
        for i, chunk in enumerate(split_field(lines)):
            embed.add_field(name=label if i == 0 else BLANK_HEADING, value=chunk, inline=False)
    return embed


CAUGHT_MARK, NOT_CAUGHT_MARK = "✅", "❌"


def catalog_embed(display_name: str, owned: set[str], breeds: frozenset[str] | None,
                  only_missing: bool = False, seen: Collection[str] | None = None,
                  uses: int | None = None) -> discord.Embed:
    """Every findable cat with whether someone has found it: custom cats by tier (rarest first), then breeds A-Z.

    Special cats come first, as a bonus outside the cats found (they're given, not found). The ones they don't
    have are only listed if they can still get them, so no limited edition ones. Shop cats come last, with their own count. With `only_missing`,
    just the cats they haven't found yet, so no special or shop cats. Hidden cats show as "???" until the person looking at it finds them: `seen` is every cat they have, or None if it's their own catalog. `breeds` is None if TheCatAPI couldn't be reached.
    `uses` is how many times they've used /catfact, to show which tiers are still locked for them.
    """
    seen = owned if seen is None else seen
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
        summary = f"**{caught_custom + caught_breeds}/{len(custom) + len(all_breeds)}** cats found"
        special_count = sum(name in owned for name in SPECIAL_CATS)
        if special_count:
            summary += f" (+{special_count} bonus)"
        if shop_names:
            summary += f" and **{sum(name in owned for name in shop_names)}/{len(shop_names)}** shop cats bought"
        if breeds is None:
            summary += "\n(Couldn't get the common breeds right now, so they aren't counted.)"
    embed = discord.Embed(title=title, description=summary, color=discord.Color.blurple())

    def add_tier(tier: str, names: list[str], hidden: frozenset[str] = frozenset()) -> None:
        """One field per tier (split into "(cont.)" fields when long). Hidden cats show as "???" until found."""
        def shown(name: str) -> str:
            return HIDDEN_CAT_TEXT if name in hidden and name not in seen else name
        if only_missing:
            lines = [shown(name) for name in names if name not in owned]
            heading = f"{len(lines)}"
        else:
            lines = [f"{CAUGHT_MARK if name in owned else NOT_CAUGHT_MARK} {shown(name)}" for name in names]
            heading = f"{sum(name in owned for name in names)}/{len(names)}"
        lock = "" if uses is None else lock_text(uses, TIER_USES_NEEDED.get(tier, 0))
        label, _ = TIERS[tier]
        for i, chunk in enumerate(split_field(lines)):
            embed.add_field(name=f"{label} ({heading}){lock}" if i == 0 else label + CONTINUED, value=chunk, inline=False)

    special_owned = [name for name in SPECIAL_CATS if name in owned]
    if not only_missing:
        label, _ = TIERS["special"]
        to_get = special_cats_to_get(owned)
        embed.add_field(name=f"{label} ({len(special_owned)}/{len(special_owned) + len(to_get)})", inline=False,
                        value="\n".join([f"{CAUGHT_MARK} {name}" for name in special_owned] + to_get))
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
    if not only_missing:
        add_tier("shop", shop_names)
    return embed


CATALOG_PAGE_LIMIT = 4000  # characters; Discord's maximum for a whole embed is 6000


def catalog_pages(catalog: discord.Embed, only_missing: bool = False) -> list[discord.Embed]:
    """Split a catalog_embed into pages if it's too long for one message. Every page has the title and counts.

    A tier's "(cont.)" heading is only kept at the top of a page. Below the rest of its tier, it's left blank.
    """
    def new_page() -> discord.Embed:
        return discord.Embed(title=catalog.title, description=catalog.description, color=catalog.color)

    pages = [new_page()]
    for field in catalog.fields:
        if pages[-1].fields and len(pages[-1]) + len(field.name) + len(field.value) > CATALOG_PAGE_LIMIT:
            pages.append(new_page())
        name = BLANK_HEADING if pages[-1].fields and field.name.endswith(CONTINUED) else field.name
        pages[-1].add_field(name=name, value=field.value, inline=field.inline)
    if len(pages) > 1:
        for number, page in enumerate(pages, start=1):
            page.set_footer(text=f"Page {number} of {len(pages)}"
                            + (f" · /catalog only_missing:{only_missing} page:{number + 1} for more"
                               if number < len(pages) else ""))
    return pages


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
                        "You don't have any points yet. Try /dailycatpoints or /sellcats!")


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
