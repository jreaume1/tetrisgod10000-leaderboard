"""/catauction and /catauctionhouse: sell cats to the highest bidder for points."""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from tetrisbot.cats.auction import MAX_START_BID, MIN_MINUTES, Auction
from tetrisbot.cats.inventory import AlreadyAuctioning, CantBid, Inventory, MissingCat
from tetrisbot.cats.panel_embeds import auction_embed, auction_house_embed, auction_result
from tetrisbot.cats.points import sell_value
from tetrisbot.cats.trade import TRADEABLE_TIERS
from tetrisbot.checks import WRONG_CHANNEL, can_ping, in_bot_channel
from tetrisbot.commands.gifts import give_first_time_cat

log = logging.getLogger(__name__)

AUTOCOMPLETE_LIMIT = 25  # the most suggestions Discord shows
RETRY_SECONDS = 60  # how long the timer waits after something goes wrong
PING_LIMIT = 50  # the most bidders to ping when an auction is cancelled, so the message is never too long


class AuctionButton(discord.ui.DynamicItem[discord.ui.Button],
                    template=r"auction:(?P<action>bid|other|cancel):(?P<auction_id>\d+):(?P<amount>\d+)"):
    """A button on an auction.

    Everything it needs is in its custom ID, so it still works after the bot restarts, and a click always
    bids the amount that was on the button, even if someone else has bid since.
    """

    def __init__(self, action: str, auction_id: int, amount: int, label: str | None,
                 style: discord.ButtonStyle = discord.ButtonStyle.secondary) -> None:
        super().__init__(discord.ui.Button(label=label, style=style, custom_id=f"auction:{action}:{auction_id}:{amount}"))
        self.action = action
        self.auction_id = auction_id
        self.amount = amount

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button,
                             match: re.Match[str]) -> "AuctionButton":
        return cls(match["action"], int(match["auction_id"]), int(match["amount"]), item.label, item.style)

    async def callback(self, interaction: discord.Interaction) -> None:
        auctions: Auctions = interaction.client.get_cog("Auctions")
        if self.action == "bid":
            await auctions.bid(interaction, self.auction_id, self.amount)
        elif self.action == "other":
            await interaction.response.send_modal(BidForm(auctions, self.auction_id, self.amount))
        else:
            await auctions.cancel(interaction, self.auction_id)


class BidForm(discord.ui.Modal, title="Place a bid"):
    """Asks how much they want to bid."""
    amount = discord.ui.Label(text="Your bid in points", component=discord.ui.TextInput(max_length=15))

    def __init__(self, auctions: "Auctions", auction_id: int, lowest: int) -> None:
        super().__init__()
        self.auctions = auctions
        self.auction_id = auction_id
        self.amount.component.placeholder = f"{lowest:,} or more"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text = self.amount.component.value.strip().replace(",", "")
        if not text.isdecimal():
            await interaction.response.send_message("⚠️ Type a whole number, like 500.", ephemeral=True)
            return
        await self.auctions.bid(interaction, self.auction_id, int(text))


def auction_view(auction: Auction) -> discord.ui.View | None:
    """The buttons for an auction, or None once it's over."""
    if auction.over:
        return None
    view = discord.ui.View(timeout=None)
    view.add_item(AuctionButton("bid", auction.id, auction.next_bid, f"Bid {auction.next_bid:,}",
                                discord.ButtonStyle.success))
    view.add_item(AuctionButton("other", auction.id, auction.next_bid, "Bid another amount"))
    view.add_item(AuctionButton("cancel", auction.id, 0, "Cancel", discord.ButtonStyle.danger))
    return view


async def pings_for(guild: discord.Guild, *user_ids: int) -> discord.AllowedMentions:
    """Allow pinging these members, except anyone who can't be pinged or has left."""
    users = []
    for user_id in user_ids:
        try:
            member = guild.get_member(user_id) or await guild.fetch_member(user_id)
        except discord.HTTPException:
            continue
        if can_ping(member):
            users.append(member)
    return discord.AllowedMentions(everyone=False, roles=False, users=users)


class Auctions(commands.Cog):
    """Auctioning cats for points."""

    def __init__(self, bot: commands.Bot, inventory: Inventory) -> None:
        self.bot = bot
        self.inventory = inventory

    async def cog_load(self) -> None:
        self.bot.add_dynamic_items(AuctionButton)  # so buttons from before a restart work

    async def cog_unload(self) -> None:
        self.timer.cancel()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Start the timer once connected. It also ends auctions that ran out while the bot was off."""
        if not self.timer.is_running():
            self.timer.start()

    @tasks.loop(seconds=1)
    async def timer(self) -> None:
        """End every auction whose time is up."""
        try:
            for auction in self.inventory.due_auctions(datetime.now(timezone.utc)):
                await self.finish(auction.id)
        except Exception:  # an error that gets out of here would stop the timer for good
            log.exception("Couldn't end an auction")
            await asyncio.sleep(RETRY_SECONDS)

    async def finish(self, auction_id: int) -> None:
        """End an auction: hand over the cats and points, then tell the channel."""
        auction = self.inventory.finish_auction(auction_id)
        if auction is None:  # already over
            return
        if auction.bidder_id is None:
            log.info("%s (%s) got %s back: nobody bid on their auction", auction.seller_name, auction.seller_id,
                     auction.cats)
        else:
            log.info("%s (%s) won %s from %s (%s) for %s points in an auction", auction.bidder_name, auction.bidder_id,
                     auction.cats, auction.seller_name, auction.seller_id, auction.bid)
        channel = self.bot.get_channel(auction.channel_id)
        if channel is None:
            log.warning("Can't see the channel an auction was in, so its result wasn't posted")
            return
        if auction.message_id is not None:
            try:
                await channel.get_partial_message(auction.message_id).edit(embed=auction_embed(auction), view=None)
            except discord.HTTPException:  # e.g. someone deleted it
                log.warning("Couldn't update an auction that ended", exc_info=True)
        people = [user_id for user_id in (auction.bidder_id, auction.seller_id) if user_id is not None]
        try:
            await channel.send(auction_result(auction), allowed_mentions=await pings_for(channel.guild, *people))
        except discord.HTTPException:
            log.warning("Couldn't post the result of an auction", exc_info=True)

    async def show(self, interaction: discord.Interaction, auction: Auction) -> None:
        """Update the auction in reply to a click on it."""
        await interaction.response.edit_message(embed=auction_embed(auction), view=auction_view(auction))

    async def bid(self, interaction: discord.Interaction, auction_id: int, amount: int) -> None:
        """Place a bid, and tell whoever was outbid."""
        user = interaction.user
        before = self.inventory.auction(auction_id)
        try:
            auction = self.inventory.bid(auction_id, user.id, user.display_name, amount, datetime.now(timezone.utc))
        except CantBid as problem:
            await self.show(interaction, before)  # the message they clicked may have been out of date
            await interaction.followup.send(f"⚠️ {problem}", ephemeral=True)
            return
        log.info("%s (%s) bid %s points on %s from %s (%s)", user.display_name, user.id, amount, auction.cats,
                 auction.seller_name, auction.seller_id)
        await self.show(interaction, auction)
        if before.bidder_id is not None:
            await interaction.followup.send(
                f"<@{before.bidder_id}> you've been outbid on [{auction.cats}]({interaction.message.jump_url})! The top bid "
                f"is now **{auction.bid:,}** points, and you got your {before.bid:,} back.",
                allowed_mentions=await pings_for(interaction.guild, before.bidder_id))
        await give_first_time_cat(interaction, self.inventory, "Auction Cat", user)

    async def cancel(self, interaction: discord.Interaction, auction_id: int) -> None:
        """Let the seller call it off, and tell everyone who bid."""
        auction = self.inventory.auction(auction_id)
        if interaction.user.id != auction.seller_id:
            await interaction.response.send_message(f"Only {auction.seller_name} can cancel this auction.", ephemeral=True)
            return
        if auction.over or datetime.now(timezone.utc) >= auction.closes_at:  # it ended just before the click
            await self.show(interaction, auction)
            await interaction.followup.send("⚠️ This auction is over.", ephemeral=True)
            return
        auction = self.inventory.finish_auction(auction_id, cancelled=True)
        log.info("%s (%s) cancelled their auction of %s, which had %s bids", auction.seller_name, auction.seller_id,
                 auction.cats, auction.bids)
        await self.show(interaction, auction)
        bidders = self.inventory.auction_bidders(auction_id)[:PING_LIMIT]
        if bidders:
            await interaction.followup.send(
                f"{auction_result(auction)}\nBidders: {' '.join(f'<@{user_id}>' for user_id in bidders)}",
                allowed_mentions=await pings_for(interaction.guild, *bidders))

    @app_commands.command(name="catauction", description="Auction your cats for points. The highest bid wins.")
    @app_commands.guild_only()
    async def cat_auction(self, interaction: discord.Interaction, cat: str,
                          minutes: app_commands.Range[int, MIN_MINUTES, None],
                          amount: app_commands.Range[int, 1, None] = 1,
                          starting_bid: app_commands.Range[int, 1, MAX_START_BID] | None = None) -> None:
        """Starts an auction in the channel.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        cat: str
            which of your cats to auction.
        minutes: int
            how long it runs (1440 is a day). It ends early after 24 hours without a bid.
        amount: int
            how many of this cat the winner gets. If not set, 1.
        starting_bid: int | None
            the lowest first bid. If not set, what the cats sell for in /sellcats.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        user = interaction.user
        found = next((each for each in self.inventory.collection(user.id) if each.name.lower() == cat.lower()), None)
        if found is None:
            await interaction.response.send_message("You don't have that cat. Pick one from the list!", ephemeral=True)
            return
        if found.tier not in TRADEABLE_TIERS:
            await interaction.response.send_message(f"{found.name} is a {found.tier} cat, so it can't be auctioned.",
                                                    ephemeral=True)
            return
        now = datetime.now(timezone.utc)
        try:
            ends_at = now + timedelta(minutes=minutes)
        except OverflowError:  # it would end after the year 9999
            await interaction.response.send_message("That's too long, even for a cat auction.", ephemeral=True)
            return
        try:
            auction = self.inventory.start_auction(
                user.id, user.display_name, found.name, amount,
                starting_bid or sell_value(found.name, found.tier) * amount,
                ends_at, interaction.channel_id, now)
        except MissingCat:
            await interaction.response.send_message(f"You only have {found.count} {found.name}.", ephemeral=True)
            return
        except AlreadyAuctioning:
            await interaction.response.send_message("You already have an auction going. Wait for it to end first.",
                                                    ephemeral=True)
            return
        try:
            sent = await interaction.response.send_message(embed=auction_embed(auction), view=auction_view(auction))
        except Exception:
            self.inventory.finish_auction(auction.id)  # nobody can see it, so give the cats back
            raise
        self.inventory.set_auction_message(auction.id, sent.message_id)
        if auction.closes_at < auction.ends_at:  # long enough that it could end early
            await interaction.followup.send(
                "Your auction ends early if 24 hours go by without a new bid. The top bidder wins, or you get your cats "
                "back if nobody has bid.\nYou can cancel it any time before it ends.", ephemeral=True)
        await give_first_time_cat(interaction, self.inventory, "Auction Cat", user)

    @cat_auction.autocomplete("cat")
    async def cat_auction_autocomplete(self, interaction: discord.Interaction,
                                       current: str) -> list[app_commands.Choice[str]]:
        """Suggest the user's own cats that can be auctioned, rarest first."""
        cats = [cat for cat in self.inventory.collection(interaction.user.id)
                if cat.tier in TRADEABLE_TIERS and current.lower() in cat.name.lower()]
        return [app_commands.Choice(name=f"{cat.name} (you have {cat.count})", value=cat.name)
                for cat in cats[:AUTOCOMPLETE_LIMIT]]

    @app_commands.command(name="catauctionhouse", description="Shows every cat auction going on right now.")
    @app_commands.guild_only()
    async def cat_auction_house(self, interaction: discord.Interaction) -> None:
        """Lists the open auctions, ending soonest first.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        """
        if not in_bot_channel(interaction):
            await interaction.response.send_message(WRONG_CHANNEL, ephemeral=True)
            return
        auctions = self.inventory.open_auctions()
        if not auctions:
            await interaction.response.send_message("There are no auctions right now. Start one with /catauction!")
            return
        await interaction.response.send_message(embed=auction_house_embed(auctions, interaction.guild_id))
