"""The rules of a cat auction."""
from datetime import datetime, timedelta
from typing import NamedTuple

MIN_MINUTES = 1  # there's no maximum
MAX_START_BID = 10_000_000
RAISE_PERCENT = 5  # how much each bid has to beat the last one by
LAST_CALL = timedelta(seconds=30)  # a bid with less time left than this resets the clock to it
QUIET_LIMIT = timedelta(hours=24)  # an auction ends after this long without a bid, so really long ones don't run forever


class Auction(NamedTuple):
    """One auction. Its cats, and the top bidder's points, are held until it's over."""
    id: int
    seller_id: int
    seller_name: str
    cat_name: str
    tier: str
    amount: int
    start_bid: int
    ends_at: datetime       # when its time is up; closes_at is when it really ends
    quiet_since: datetime   # the newest bid, or when it started
    channel_id: int
    message_id: int | None  # None until it's posted
    bidder_id: int | None   # the top bidder, or None before the first bid
    bidder_name: str | None
    bid: int                # the top bid, 0 before the first one
    bids: int               # how many bids there have been
    over: bool
    cancelled: bool         # the seller called it off, so nobody won

    @property
    def cats(self) -> str:
        """'Pingus ×2'"""
        return f"{self.cat_name} ×{self.amount}"

    @property
    def closes_at(self) -> datetime:
        """When it ends if nobody bids from now on."""
        return min(self.ends_at, self.quiet_since + QUIET_LIMIT)

    @property
    def next_bid(self) -> int:
        """The lowest bid it takes right now."""
        if self.bidder_id is None:
            return self.start_bid
        return self.bid + -(-self.bid * RAISE_PERCENT // 100)  # rounded up, so it's always at least 1 more
