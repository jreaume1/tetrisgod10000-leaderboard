"""How the /cattradeup, /sellcats, /catshop, /cattrade, /catauction, /catauctionhouse, /undosale and
/undopurchase messages look."""
from collections.abc import Collection, Iterable, Mapping, Sequence

import discord

from tetrisbot.cats.auction import LAST_CALL, Auction
from tetrisbot.cats.catalog import TIERS, CustomCat
from tetrisbot.cats.embeds import HIDDEN_CAT_TEXT, lock_text, split_field
from tetrisbot.cats.inventory import FoundCat, Purchase, Sale, Wallet
from tetrisbot.cats.points import (
    CATFACT_COST,
    CATFACT_DOUBLES_EVERY,
    CATFACT_POINTS,
    MEOW_POINTS,
    SELL_VALUE,
    next_bonus,
    sell_value,
    streak_points,
)
from tetrisbot.cats.rolls import CAT_CHANCES
from tetrisbot.cats.trade import CatTrade
from tetrisbot.cats.tradeup import TRADE_UPS, trade_up_odds


def tier_emoji(tier: str) -> str:
    """The coloured dot from a tier's label."""
    return TIERS[tier][0].split()[0]


def trade_up_embed(tier: str, spares: Mapping[str, Mapping[str, int]], chosen: Mapping[str, int],
                   owned: Collection[str], note: str = "", current: str | None = None) -> discord.Embed:
    """The /cattradeup panel: spare cats in every tier, the ones put in, and what they could turn into.

    `spares` is tier -> cat -> how many can be traded. Hidden cats show as "???" unless they're in `owned`.
    """
    cost, reward_tier = TRADE_UPS[tier]
    label, color = TIERS[reward_tier]
    text = f"Swap **{cost}** duplicate {tier} cats for a random {reward_tier} cat. You always keep one of each cat."
    if current:
        text += f"\n\n**{current}**: {chosen.get(current, 0)} in, out of {spares[tier].get(current, 0)} spare"
    embed = discord.Embed(title="⬆️ Cat trade-up", description=f"{note}\n\n{text}" if note else text, color=color)
    embed.add_field(name="Your spares:", inline=False, value=" · ".join(
        f"{tier_emoji(name)} {sum(spares[name].values())}/{trade.cost}" for name, trade in TRADE_UPS.items()))
    embed.add_field(name=f"Putting in ({sum(chosen.values())}/{cost}):", inline=False,
                    value=cat_list(chosen) or "Nothing yet. Pick cats below or press Auto-fill.")
    # Hidden cats go last, so their place doesn't give them away
    odds = sorted(trade_up_odds(tier), key=lambda item: (item[0].get("hidden", False), -item[1], item[0]["name"].lower()))
    lines = [f"{shown_name(cat, owned)}: {chance:.1%}" for cat, chance in odds]
    for i, chunk in enumerate(split_field(lines)):
        embed.add_field(name=f"You could get ({label}):" if i == 0 else f"{label} (cont.)", value=chunk, inline=False)
    embed.set_footer(text="✨ Legendary cats only come from /catfact")
    return embed


def shown_name(cat: CustomCat, owned: Collection[str]) -> str:
    """A cat's name, or "???" if it's a hidden cat they haven't found."""
    return HIDDEN_CAT_TEXT if cat.get("hidden") and cat["name"] not in owned else cat["name"]


def spin_embed(names: Sequence[str], title: str, color: discord.Color) -> discord.Embed:
    """One frame of a spin: three cats going by, with the marker on the middle one.

    The marker only goes after the name: anything before it would push that row out of line with the others.
    """
    above, middle, below = names
    return discord.Embed(title=title, description=f"{above}\n**{middle}** ◀\n{below}", color=color)


def cat_list(cats: Mapping[str, int]) -> str:
    """'Bombay ×3, Siamese ×1', cut off with "and N more" if it's too long for a field."""
    names = [f"{name} ×{count}" for name, count in cats.items()]
    first = split_field(names, limit=900)[0].split("\n") if names else []
    return ", ".join(first) + (f" and {len(names) - len(first)} more" if len(names) > len(first) else "")


def price_range(tier: str) -> str:
    """'300 to 600': what the cats in a tier sell for."""
    prices = {SELL_VALUE[tier], *(sell_value(cat["name"], tier) for cat, _ in CAT_CHANCES if cat["tier"] == tier)}
    low, high = min(prices), max(prices)
    return f"{low:,}" if low == high else f"{low:,} to {high:,}"


def wallet_text(wallet: Wallet, who: str = "You have") -> str:
    """'You have 1,250 points · 🔥 3-day streak'. For someone else, `who` is like "<@123> has"."""
    return f"{who} **{wallet.points:,}** point{'s' if wallet.points != 1 else ''}" + (f" · 🔥 {wallet.streak}-day streak" if wallet.streak else "")


def sell_embed(tier: str, spares: Mapping[str, Mapping[str, int]], chosen: Mapping[str, int], points: int, wallet: Wallet,
               note: str = "", current: str | None = None) -> discord.Embed:
    """The /sellcats panel: spare cats in every tier, the ones being sold, and what they sell for (`points`)."""
    text = f"{wallet_text(wallet)}\nSell duplicate cats for points to spend in /catshop. You always keep one of each cat."
    tier_of = {name: spare_tier for spare_tier, cats in spares.items() for name in cats}
    if current in tier_of:
        text += (f"\n\n**{current}**: selling {chosen.get(current, 0)} of your {spares[tier_of[current]][current]} spare, "
                 f"{sell_value(current, tier_of[current]):,} points each")
    embed = discord.Embed(title="💰 Sell cats", description=f"{note}\n\n{text}" if note else text, color=TIERS[tier][1])
    embed.add_field(name="Your spares:", inline=False, value="\n".join(
        f"{TIERS[name][0]}: {sum(spares[name].values())} ({price_range(name)} points each)" for name in SELL_VALUE))
    embed.add_field(name=f"Selling ({sum(chosen.values())} for {points:,} points):", inline=False,
                    value=cat_list(chosen) or "Nothing yet. Pick a cat below, then choose how many.")
    return embed


def undo_sale_embed(name: str, sale: Sale | None, points: int, note: str = "", *, any_sales: bool = True) -> discord.Embed:
    """The /undosale panel: the picked sale, and what undoing it does to the player's points (now `points`)."""
    if sale is None:
        text = "Pick a sale below." if any_sales else f"{name} has no sales to undo."
    else:
        text = (f"Sold {discord.utils.format_dt(sale.sold_at, 'f')} for **{sale.points:,}** points.\n"
                f"{name} has **{points:,}** points now.")
        if points < sale.points:
            text += (f"\n\n🚫 They've spent some of these points and need **{sale.points - points:,}** more before this can be "
                     f"undone. The override undoes it anyway and leaves them at **{points - sale.points:,}** points.")
    embed = discord.Embed(title=f"↩️ {name}'s sales", description=f"{note}\n\n{text}" if note else text,
                          color=discord.Color.blurple())
    lines = [f"{cat} ×{count}" for cat, count in sale.cats.items()] if sale else []
    for i, chunk in enumerate(split_field(lines, limit=900)):
        embed.add_field(name="They get back:" if i == 0 else "(cont.)", value=chunk.replace("\n", ", "), inline=False)
    return embed


def undo_purchase_embed(name: str, purchase: Purchase | None, points: int, note: str = "", *, has_cat: bool = True,
                        any_purchases: bool = True) -> discord.Embed:
    """The /undopurchase panel: the picked purchase, and what undoing it does. `points` is what the player has now."""
    if purchase is None:
        text = "Pick a purchase below." if any_purchases else f"{name} has no purchases to undo."
    else:
        text = (f"Bought **{purchase.cat_name}** {discord.utils.format_dt(purchase.bought_at, 'f')} for "
                f"**{purchase.price:,}** points.\n")
        text += (f"Undoing it takes the cat back and leaves {name} with **{points + purchase.price:,}** points "
                 f"(**{points:,}** now)." if has_cat else
                 f"\n🚫 {name} doesn't have this cat anymore, so this can't be undone. It was traded or auctioned away.")
    return discord.Embed(title=f"↩️ {name}'s purchases", description=f"{note}\n\n{text}" if note else text,
                         color=discord.Color.blurple())


def sell_review_embed(selling: Mapping[str, int], points: int, emptied: Sequence[str], everything: bool,
                      note: str = "") -> discord.Embed:
    """What they're about to sell, before anything is sold.

    It warns them when that's every duplicate from the `emptied` tiers, or every duplicate they have (`everything`).
    """
    count = sum(selling.values())
    cats = f"{count} cat{'s' if count != 1 else ''}"
    if emptied:
        title, color = "⚠️ Are you sure?", discord.Color.red()
        text = (f"This sells **every {'' if everything else ' and '.join(emptied) + ' '}duplicate you have**: {cats} for "
                f"**{points:,}** points. You'll keep one of each cat.")
    else:
        title, color = "Review your sale", discord.Color.blurple()
        text = f"This sells {cats} for **{points:,}** points."
    embed = discord.Embed(title=title, description=f"{note}\n\n{text}" if note else text, color=color)
    embed.add_field(name="Selling:", value=cat_list(selling), inline=False)
    return embed


def locks(cat: CustomCat, uses: int, cats: int) -> str:
    """What someone still needs to unlock a shop cat, like ' · 🔒 12/250 catfacts' or ' · 🔒 40/50 cats', or nothing.

    `cats` is how many different cats they have.
    """
    return lock_text(uses, cat.get("uses_needed", 0)) + lock_text(cats, cat.get("cats_needed", 0), "cats")


def price_text(cat: CustomCat, uses: int, cats: int) -> str:
    """'800 points', plus what they still need to unlock it."""
    return f"{cat['price']:,} points{locks(cat, uses, cats)}"


def shop_line(cat: CustomCat, owned: Collection[str], uses: int) -> str:
    """One cat on the shop's list."""
    if cat["name"] in owned:
        return f"✅ {cat['name']} (yours)"
    return f"**{cat['name']}**: {price_text(cat, uses, len(owned))}"


def shop_embed(wallet: Wallet, owned: Collection[str], uses: int, cats: Iterable[CustomCat], heading: str,
               note: str = "") -> discord.Embed:
    """The /catshop panel: these shop cats, in this order, under the heading."""
    text = (f"{wallet_text(wallet)}\nGet points by selling duplicates with /sellcats, from /meow (+{MEOW_POINTS}), "
            f"and once a day from /dailycatpoints (+{streak_points(wallet.streak + 1)} next time). "
            f"Each /catfact costs {CATFACT_COST} (double after every {CATFACT_DOUBLES_EVERY} in a day) and gives "
            f"{CATFACT_POINTS['common'][0]} to {CATFACT_POINTS['legendary'][1]:,} back, more for rarer cats.")
    if bonus := next_bonus(uses):
        text += f"\nNext /catfact bonus: **{bonus[1]:,}** points at {bonus[0]:,} uses (you're at {uses:,})."
    embed = discord.Embed(title="🛒 Cat shop", description=f"{note}\n\n{text}" if note else text, color=TIERS["shop"][1])
    lines = [shop_line(cat, owned, uses) for cat in cats]
    for i, chunk in enumerate(split_field(lines or ["The shop is empty right now. Check back soon!"])):
        embed.add_field(name=heading if i == 0 else "More cats:", value=chunk, inline=False)
    return embed


def offer_lines(offer: Mapping[str, int], cats: Iterable[FoundCat], *, warn: bool = True) -> list[str]:
    """One line per cat someone gives, rarest first, warning about each one that leaves them without that cat."""
    return [f"{tier_emoji(cat.tier)} {cat.name} ×{offer[cat.name]}"
            + (" ⚠️ last one" if warn and offer[cat.name] >= cat.count else "")
            for cat in cats if cat.name in offer]


def add_side(embed: discord.Embed, title: str, lines: list[str]) -> None:
    """Add everything one side gives or got, over several fields if needed, so no cat is ever left out."""
    for i, chunk in enumerate(split_field(lines or ["Nothing"])):
        embed.add_field(name=title if i == 0 else "(cont.)", value=chunk, inline=False)


def trade_embed(trade: CatTrade, names: Mapping[int, str], collections: Mapping[int, list[FoundCat]],
                note: str = "") -> discord.Embed:
    """The open trade both players see: what each side gives, and who has agreed."""
    text = "Put in your cats, then both press **Ready**, then both press **Confirm trade**."
    embed = discord.Embed(title="🤝 Cat trade", description=f"{note}\n\n{text}" if note else text,
                          color=discord.Color.green() if len(trade.ready) == 2 else discord.Color.blurple())
    for user_id in trade.players:
        state = ("🤝 Confirmed" if user_id in trade.confirmed else "✅ Ready" if user_id in trade.ready else "⏳ Not ready")
        offer = trade.offers[user_id]
        add_side(embed, f"{names[user_id]} gives ({sum(offer.values())}) · {state}",
                 offer_lines(offer, collections[user_id]))
    embed.set_footer(text="Shop cats, special cats and points can't be traded.")
    return embed


def trade_done_embed(trade: CatTrade, names: Mapping[int, str],
                     collections: Mapping[int, list[FoundCat]]) -> discord.Embed:
    """What each player got, after the trade went through (`collections` is what they have now)."""
    embed = discord.Embed(title="🤝 Trade complete!", color=discord.Color.gold())
    for user_id in trade.players:
        got = trade.offers[trade.other(user_id)]
        add_side(embed, f"{names[user_id]} got ({sum(got.values())})", offer_lines(got, collections[user_id], warn=False))
    return embed


def offer_embed(offer: Mapping[str, int], owned: Mapping[str, FoundCat], current: FoundCat | None,
                note: str = "") -> discord.Embed:
    """Someone's private panel for choosing what they give."""
    text = "Pick a cat to put one in, then use the buttons to change how many."
    if current:
        text = f"**{current.name}**: giving {offer.get(current.name, 0)} of your {current.count}"
    embed = discord.Embed(title="🎒 Your side of the trade", description=f"{note}\n\n{text}" if note else text,
                          color=discord.Color.blurple())
    add_side(embed, f"You're giving ({sum(offer.values())}):", offer_lines(offer, owned.values()))
    return embed


def auction_result(auction: Auction) -> str:
    """How an auction ended."""
    if auction.cancelled:
        return (f"<@{auction.seller_id}> cancelled their auction of **{auction.cats}**."
                + (f" <@{auction.bidder_id}> got their **{auction.bid:,}** points back." if auction.bidder_id else ""))
    if auction.bidder_id is None:
        return f"Nobody bid on **{auction.cats}**, so <@{auction.seller_id}> got it back."
    return f"<@{auction.bidder_id}> won **{auction.cats}** from <@{auction.seller_id}> for **{auction.bid:,}** points!"


def bid_text(auction: Auction) -> str:
    """'Top bid: 6,200 points by @Bob (4 bids)', or the starting bid if nobody has bid."""
    if auction.bidder_id is None:
        return f"Starting bid: **{auction.start_bid:,}** points"
    return (f"Top bid: **{auction.bid:,}** points by <@{auction.bidder_id}> "
            f"({auction.bids} bid{'s' if auction.bids != 1 else ''})")


def ends_text(auction: Auction) -> str:
    """'ends in 12 minutes', which Discord counts down by itself."""
    return (f"ends {discord.utils.format_dt(auction.closes_at, 'R')}"
            + (" unless someone bids" if auction.closes_at < auction.ends_at else ""))


def auction_embed(auction: Auction) -> discord.Embed:
    """The auction everyone sees: the cats, the top bid and when it ends, or how it ended."""
    label, color = TIERS[auction.tier]
    if auction.over:
        return discord.Embed(title="Auction cancelled" if auction.cancelled else "Auction over",
                             description=auction_result(auction), color=discord.Color.light_grey())
    embed = discord.Embed(title=f"{auction.seller_name} is auctioning {auction.cats}", color=color,
                          description=f"{label}\n\n{bid_text(auction)}\nThis {ends_text(auction)}")
    seconds = int(LAST_CALL.total_seconds())
    embed.set_footer(text="Your points are held while you're the top bidder.\n"
                          f"A bid in the last {seconds} seconds resets the clock to {seconds} seconds."
                          + ("\nIf 24 hours go by without a new bid, the top bidder wins."
                             if auction.closes_at < auction.ends_at else ""))
    return embed


def auction_house_embed(auctions: Sequence[Auction], guild_id: int) -> discord.Embed:
    """Every open auction, with a link to each one. If they don't all fit, the ones ending last are left out."""
    entries = []
    for auction in auctions:
        cats = f"**{auction.cats}**"
        if auction.message_id is not None:
            cats = f"[{cats}](https://discord.com/channels/{guild_id}/{auction.channel_id}/{auction.message_id})"
        entries.append(f"{tier_emoji(auction.tier)} {cats} from <@{auction.seller_id}>, {ends_text(auction)}\n"
                       f"{bid_text(auction)}")
    shown, length = [], 0
    for entry in entries:
        length += len(entry) + 2
        if length > 4000:  # Discord allows 4,096 characters
            break
        shown.append(entry)
    embed = discord.Embed(title="Cat auction house", description="\n\n".join(shown), color=discord.Color.gold())
    more = len(entries) - len(shown)
    embed.set_footer(text=(f"And {more} more. " if more else "") + "Click a cat to go to its auction and bid.")
    return embed
