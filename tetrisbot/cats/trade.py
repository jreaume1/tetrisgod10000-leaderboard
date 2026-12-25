"""A trade between two players while it's still open: who gives what, and who has agreed to it."""
import time
from collections.abc import Mapping

from tetrisbot.cats.points import SELL_VALUE

# Special and shop cats can't be traded: one is a gift, the other only comes from spending points
TRADEABLE_TIERS: tuple[str, ...] = tuple(SELL_VALUE)
MAX_KINDS = 25  # the most different cats each side can put in, so the whole trade always fits in one message
LOOK_AGAIN_SECONDS = 3.0  # how long Ready doesn't work after the other player changes their cats


class CatTrade:
    """The state of one trade. Both players have to be ready, then both have to confirm.

    Any change to the cats takes both players back to not ready, so what they confirm is what they get.
    """

    def __init__(self, player: int, other: int) -> None:
        self.players = (player, other)
        self.offers: dict[int, dict[str, int]] = {player: {}, other: {}}  # user ID -> cat -> how many they give
        self.ready: set[int] = set()
        self.confirmed: set[int] = set()
        self.over = False
        self._changed_at: dict[int, float] = {}

    def other(self, user_id: int) -> int:
        """The player someone is trading with."""
        first, second = self.players
        return second if user_id == first else first

    @property
    def empty(self) -> bool:
        """True if nobody has put a cat in."""
        return not any(self.offers.values())

    def put(self, user_id: int, name: str, count: int) -> bool:
        """Set how many of a cat someone gives (0 takes it out). Returns False if their side is full or the trade is over."""
        offer = self.offers[user_id]
        if self.over or (count and name not in offer and len(offer) >= MAX_KINDS):
            return False
        if count:
            offer[name] = count
        else:
            offer.pop(name, None)
        self.reset(user_id)
        return True

    def keep_only(self, user_id: int, owned: Mapping[str, int]) -> None:
        """Take out whatever someone doesn't have anymore."""
        self.offers[user_id] = {name: min(count, owned[name]) for name, count in self.offers[user_id].items()
                                if owned.get(name)}

    def reset(self, changed_by: int) -> None:
        """Take both players back to not ready, because this one changed their cats."""
        self.ready.clear()
        self.confirmed.clear()
        self._changed_at[changed_by] = time.monotonic()

    def just_changed(self, user_id: int) -> bool:
        """True if the other player changed their cats a moment ago, so this one may not have seen it yet."""
        changed_at = self._changed_at.get(self.other(user_id))
        return changed_at is not None and time.monotonic() - changed_at < LOOK_AGAIN_SECONDS
