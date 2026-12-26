"""Each user's cat collection, points and daily streak, and the auctions, saved in SQLite."""
import json
import sqlite3
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from tetrisbot.cats.auction import LAST_CALL, Auction
from tetrisbot.cats.points import (
    CATFACT_BONUSES,
    MEOW_COOLDOWN,
    MEOW_POINTS,
    MEOWS_PER_DAY,
    cat_day,
    catfact_cost,
    next_cat_day,
    streak_points,
)
from tetrisbot.cats.rolls import cat_rarity
from tetrisbot.config import TETRISBOT_USER_ID


class FoundCat(NamedTuple):
    """One line of a user's collection."""
    name: str
    tier: str
    count: int


class FoundCatDetail(NamedTuple):
    """One cat in a user's collection, with when they first found it."""
    tier: str
    count: int
    first_found: datetime


class NotEnoughSpares(Exception):
    """A trade-up or sale would use up all of someone's cats of one kind."""


class MissingCat(Exception):
    """Someone in a trade doesn't have a cat they're supposed to give."""

    def __init__(self, user_id: int, cat_name: str) -> None:
        super().__init__(f"{user_id} doesn't have enough {cat_name}")
        self.user_id = user_id


class CantBuy(Exception):
    """Someone can't afford a shop cat, or already has it."""


class CantUndo(Exception):
    """A sale was already undone, or the points it paid have been spent. Or a purchase was, or its cat is gone."""


class AlreadyAuctioning(Exception):
    """Someone already has an auction going."""


class CantBid(Exception):
    """A bid that doesn't count. The message says why, for the person bidding."""


class Sale(NamedTuple):
    """One use of /sellcats that can still be undone."""
    id: int
    sold_at: datetime
    cats: dict[str, int]  # cat -> how many
    points: int


class Purchase(NamedTuple):
    """One cat bought in /catshop that can still be undone."""
    id: int
    bought_at: datetime
    cat_name: str
    price: int


class Wallet(NamedTuple):
    """Someone's points and how many days in a row they've used /dailycatpoints."""
    points: int
    streak: int


class Meow(NamedTuple):
    """How someone's /meow went."""
    worked: bool       # False, with no points, if they've used them all today or have to wait
    uses: int          # how many times they've used it today
    next_at: datetime  # when they can use it next


class LeaderboardEntry(NamedTuple):
    """One user's place on /catleaderboard. Special cats count as different cats and as custom cats."""
    user_id: int
    different: int  # how many different cats they have
    custom: int     # how many of those are custom cats (Pingus, Slungus, special cats...), not breeds
    caught: int     # how many cats they've caught with /catfact, repeats included (so no special cats or trade-ups)
    # how many different cats they have in each tier, which breaks ties in the ranking
    legendary: int = 0
    epic: int = 0
    rare: int = 0
    uncommon: int = 0


class Inventory:
    """The cat collection database (one row per user and cat)."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS found_cats (
                user_id     INTEGER NOT NULL,
                cat_name    TEXT    NOT NULL,
                tier        TEXT    NOT NULL,
                count       INTEGER NOT NULL DEFAULT 1,
                first_found TEXT    NOT NULL,
                PRIMARY KEY (user_id, cat_name)
            )
        """)
        self._create_catfact_uses()
        if "bonus_at" not in {column[1] for column in self._db.execute("PRAGMA table_info(catfact_uses)")}:
            # How many uses they've had the bonuses for. Everyone starts at 0, so nobody misses out on earlier ones
            self._db.execute("ALTER TABLE catfact_uses ADD COLUMN bonus_at INTEGER NOT NULL DEFAULT 0")
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS wallets (
                user_id  INTEGER PRIMARY KEY,
                points   INTEGER NOT NULL DEFAULT 0,
                streak   INTEGER NOT NULL DEFAULT 0,
                last_day TEXT  -- the last day they got their daily points, for the streak
            )
        """)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS catfact_days (
                user_id INTEGER PRIMARY KEY,
                day     TEXT    NOT NULL,  -- the last day they used /catfact
                uses    INTEGER NOT NULL   -- how many times they paid for it that day, which decides the price
            )
        """)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS meows (
                user_id INTEGER PRIMARY KEY,
                day     TEXT    NOT NULL,  -- the last day they used /meow
                uses    INTEGER NOT NULL,  -- how many times they used it that day
                last_at TEXT               -- when they last used it, for the wait between them
            )
        """)
        if "last_at" not in {column[1] for column in self._db.execute("PRAGMA table_info(meows)")}:
            self._db.execute("ALTER TABLE meows ADD COLUMN last_at TEXT")  # /meow didn't have a wait at first
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS sales (
                id      INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                sold_at TEXT    NOT NULL,
                cats    TEXT    NOT NULL,  -- JSON: cat -> [tier, how many]
                points  INTEGER NOT NULL,
                undone  INTEGER NOT NULL DEFAULT 0
            )
        """)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id        INTEGER PRIMARY KEY,
                user_id   INTEGER NOT NULL,
                bought_at TEXT    NOT NULL,
                cat_name  TEXT    NOT NULL,
                price     INTEGER NOT NULL,
                undone    INTEGER NOT NULL DEFAULT 0
            )
        """)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS auctions (
                id          INTEGER PRIMARY KEY,
                seller_id   INTEGER NOT NULL,
                seller_name TEXT    NOT NULL,
                cat_name    TEXT    NOT NULL,
                tier        TEXT    NOT NULL,
                amount      INTEGER NOT NULL,
                start_bid   INTEGER NOT NULL,
                ends_at     TEXT    NOT NULL,
                channel_id  INTEGER NOT NULL,
                message_id  INTEGER,
                bidder_id   INTEGER,
                bidder_name TEXT,
                bid         INTEGER NOT NULL DEFAULT 0,
                bids        INTEGER NOT NULL DEFAULT 0,
                over        INTEGER NOT NULL DEFAULT 0,
                cancelled   INTEGER NOT NULL DEFAULT 0,
                quiet_since TEXT,             -- the newest bid, or when it started
                first_found TEXT    NOT NULL  -- when the seller first found the cat, in case it goes back to them
            )
        """)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS auction_bidders (  -- everyone who has bid, outbid or not
                auction_id INTEGER NOT NULL,
                user_id    INTEGER NOT NULL,
                PRIMARY KEY (auction_id, user_id)
            )
        """)
        # The first versions of /catauction didn't have these columns
        columns = {column[1] for column in self._db.execute("PRAGMA table_info(auctions)")}
        if "cancelled" not in columns:
            self._db.execute("ALTER TABLE auctions ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0")
        if "quiet_since" not in columns:
            with self._db:
                self._db.execute("ALTER TABLE auctions ADD COLUMN quiet_since TEXT")
                self._db.execute("UPDATE auctions SET quiet_since = ?", (datetime.now(timezone.utc).isoformat(),))

    def _create_catfact_uses(self) -> None:
        """Add the table that counts /catfact uses, which trading cats away mustn't change.

        The first time, it's filled in from the collections: before trade-ups existed, every cat someone
        had (except special cats, which are given) was one /catfact use.
        """
        if self._db.execute("SELECT 1 FROM sqlite_master WHERE name = 'catfact_uses'").fetchone():
            return
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")  # so the table is never left without its first counts
            self._db.execute("CREATE TABLE catfact_uses (user_id INTEGER PRIMARY KEY, uses INTEGER NOT NULL)")
            self._db.execute("""
                INSERT INTO catfact_uses (user_id, uses)
                SELECT user_id, SUM(count) FROM found_cats WHERE tier != 'special' GROUP BY user_id
            """)

    def record(self, user_id: int, cat_name: str, tier: str) -> int:
        """Add a caught or given cat to a user's collection and return how many of that cat they now have."""
        with self._db:  # saves the change, or undoes it if something fails
            if tier != "special":  # special cats are given, not caught with /catfact
                self._db.execute("INSERT INTO catfact_uses (user_id, uses) VALUES (?, 1) "
                                 "ON CONFLICT (user_id) DO UPDATE SET uses = uses + 1", (user_id,))
            return self._add(user_id, cat_name, tier)

    def give_missing(self, user_id: int, cats: Mapping[str, str]) -> list[str]:
        """Give someone one of each cat they don't have yet and return those cats' names. `cats` is name -> tier.

        These don't count as /catfact uses.
        """
        with self._db:
            missing = [name for name in cats if not self.has(user_id, name)]
            for name in missing:
                self._add(user_id, name, cats[name])
        return missing

    def trade_up(self, user_id: int, spent: Mapping[str, int], cat_name: str, tier: str) -> int:
        """Swap some of a user's spare cats for a new one and return how many of the new cat they now have.

        It's all or nothing: if they don't have the spares (one of each cat has to stay), this raises
        NotEnoughSpares and changes nothing.
        """
        with self._db:
            self._take_spares(user_id, spent)
            return self._add(user_id, cat_name, tier)

    def trade(self, user_id: int, gives: Mapping[str, int], other_id: int, other_gives: Mapping[str, int]) -> None:
        """Swap cats between two users, last copies included. Raises MissingCat and changes nothing if one is missing."""
        with self._db:
            # Take from both before giving to either, so nobody can pay with a cat they're only just getting
            taken = [(other_id, *cat) for cat in self._take(user_id, gives)]
            taken += [(user_id, *cat) for cat in self._take(other_id, other_gives)]
            for receiver_id, name, tier, amount in taken:
                self._add(receiver_id, name, tier, amount)

    def _take(self, user_id: int, cats: Mapping[str, int]) -> list[tuple[str, str, int]]:
        """Take cats away, last copies included, and return them as (name, tier, how many).

        Call it inside `with self._db`.
        """
        taken = []
        for name, amount in cats.items():
            found = self.find(user_id, name)
            if amount < 1 or found is None or found.count < amount:
                raise MissingCat(user_id, name)
            if found.count == amount:
                self._db.execute("DELETE FROM found_cats WHERE user_id = ? AND cat_name = ?", (user_id, name))
            else:
                self._db.execute("UPDATE found_cats SET count = count - ? WHERE user_id = ? AND cat_name = ?",
                                 (amount, user_id, name))
            taken.append((name, found.tier, amount))
        return taken

    def sell(self, user_id: int, sold: Mapping[str, int], points: int) -> None:
        """Swap some of a user's spare cats for points, or raise NotEnoughSpares and change nothing.

        The sale is saved, so /undosale can reverse it.
        """
        with self._db:
            self._take_spares(user_id, sold)
            self._add_points(user_id, points)
            # The tier is needed to give a cat back to someone who has traded away their last one since
            cats = {name: (self.find(user_id, name).tier, count) for name, count in sold.items()}
            self._db.execute("INSERT INTO sales (user_id, sold_at, cats, points) VALUES (?, ?, ?, ?)",
                             (user_id, datetime.now(timezone.utc).isoformat(), json.dumps(cats), points))

    def sales(self, user_id: int, limit: int) -> list[Sale]:
        """A user's newest sales that haven't been undone, newest first."""
        rows = self._db.execute("SELECT id, sold_at, cats, points FROM sales WHERE user_id = ? AND NOT undone "
                                "ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()
        return [Sale(sale_id, datetime.fromisoformat(sold_at),
                     {name: count for name, (_, count) in json.loads(cats).items()}, points)
                for sale_id, sold_at, cats, points in rows]

    def undo_sale(self, sale_id: int, *, override: bool = False) -> tuple[Sale, int]:
        """Give back a sale's cats and take back its points. Returns the sale and the points they have left.

        Raises CantUndo and changes nothing if it was already undone, or if they've spent the points.
        With `override`, spent points don't matter: they go below zero instead.
        """
        with self._db:
            row = self._db.execute("UPDATE sales SET undone = 1 WHERE id = ? AND NOT undone "
                                   "RETURNING user_id, sold_at, cats, points", (sale_id,)).fetchone()
            if row is None:
                raise CantUndo(sale_id)
            user_id, sold_at, cats, points = row
            (left,) = self._db.execute("UPDATE wallets SET points = points - ? WHERE user_id = ? RETURNING points",
                                       (points, user_id)).fetchone()
            if left < 0 and not override:
                raise CantUndo(sale_id)
            cats = json.loads(cats)
            for name, (tier, count) in cats.items():
                self._add(user_id, name, tier, count)
        return Sale(sale_id, datetime.fromisoformat(sold_at), {name: count for name, (_, count) in cats.items()}, points), left

    def start_auction(self, seller_id: int, seller_name: str, cat_name: str, amount: int, start_bid: int,
                      ends_at: datetime, channel_id: int, now: datetime) -> Auction:
        """Take the cats from the seller and put them up for auction.

        Raises AlreadyAuctioning or MissingCat and changes nothing if they can't.
        """
        with self._db:
            if self._db.execute("SELECT 1 FROM auctions WHERE seller_id = ? AND NOT over", (seller_id,)).fetchone():
                raise AlreadyAuctioning(seller_id)
            found = self.find(seller_id, cat_name)
            ((_, tier, _),) = self._take(seller_id, {cat_name: amount})
            (auction_id,) = self._db.execute(
                "INSERT INTO auctions (seller_id, seller_name, cat_name, tier, amount, start_bid, ends_at, channel_id, "
                "first_found, quiet_since) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                (seller_id, seller_name, cat_name, tier, amount, start_bid, ends_at.isoformat(), channel_id,
                 found.first_found.isoformat(), now.isoformat())).fetchone()
        return self.auction(auction_id)

    def set_auction_message(self, auction_id: int, message_id: int) -> None:
        """Save which message an auction is in."""
        with self._db:
            self._db.execute("UPDATE auctions SET message_id = ? WHERE id = ?", (message_id, auction_id))

    def auction(self, auction_id: int) -> Auction:
        """One auction, open or over."""
        row = self._db.execute(f"SELECT {', '.join(Auction._fields)} FROM auctions WHERE id = ?", (auction_id,)).fetchone()
        auction = Auction(*row)
        return auction._replace(ends_at=datetime.fromisoformat(auction.ends_at),
                                quiet_since=datetime.fromisoformat(auction.quiet_since),
                                over=bool(auction.over), cancelled=bool(auction.cancelled))

    def open_auctions(self) -> list[Auction]:
        """Every auction that isn't over, ending soonest first."""
        rows = self._db.execute("SELECT id FROM auctions WHERE NOT over ORDER BY id").fetchall()
        return sorted((self.auction(auction_id) for (auction_id,) in rows), key=lambda auction: auction.closes_at)

    def due_auctions(self, now: datetime) -> list[Auction]:
        """The open auctions whose time is up, or that nobody has bid on for too long."""
        return [auction for auction in self.open_auctions() if auction.closes_at <= now]

    def bid(self, auction_id: int, bidder_id: int, bidder_name: str, amount: int, now: datetime) -> Auction:
        """Hold a bidder's points as the new top bid and give the last top bidder theirs back.

        Raises CantBid and changes nothing if the bid doesn't count.
        """
        with self._db:
            auction = self.auction(auction_id)
            if auction.over or now >= auction.closes_at:
                raise CantBid("This auction is over.")
            if bidder_id == auction.seller_id:
                raise CantBid("You can't bid on your own auction.")
            if bidder_id == auction.bidder_id:
                raise CantBid("You're already the top bidder.")
            if amount < auction.next_bid:
                raise CantBid(f"You have to bid at least {auction.next_bid:,} points now.")
            paid = self._db.execute("UPDATE wallets SET points = points - ? WHERE user_id = ? AND points >= ?",
                                    (amount, bidder_id, amount))
            if paid.rowcount == 0:
                raise CantBid(f"You don't have {amount:,} points.")
            if auction.bidder_id is not None:
                self._add_points(auction.bidder_id, auction.bid)
            self._db.execute(
                "UPDATE auctions SET bidder_id = ?, bidder_name = ?, bid = ?, bids = bids + 1, ends_at = ?, "
                "quiet_since = ? WHERE id = ?",
                (bidder_id, bidder_name, amount, max(auction.ends_at, now + LAST_CALL).isoformat(), now.isoformat(),
                 auction_id))
            self._db.execute("INSERT OR IGNORE INTO auction_bidders (auction_id, user_id) VALUES (?, ?)",
                             (auction_id, bidder_id))
        return self.auction(auction_id)

    def auction_bidders(self, auction_id: int) -> list[int]:
        """Everyone who has bid on an auction, with the top bidder first."""
        top = self.auction(auction_id).bidder_id
        rows = self._db.execute("SELECT user_id FROM auction_bidders WHERE auction_id = ?", (auction_id,)).fetchall()
        return ([] if top is None else [top]) + [user_id for (user_id,) in rows if user_id != top]

    def finish_auction(self, auction_id: int, *, cancelled: bool = False) -> Auction | None:
        """End an auction: the top bidder gets the cats and the seller the points, or the seller gets the cats back.

        If it's `cancelled`, the seller gets the cats back and the top bidder their points.
        Returns None and changes nothing if it was already over.
        """
        with self._db:
            row = self._db.execute("UPDATE auctions SET over = 1, cancelled = ? WHERE id = ? AND NOT over "
                                   "RETURNING first_found", (cancelled, auction_id)).fetchone()
            if row is None:
                return None
            auction = self.auction(auction_id)
            if cancelled or auction.bidder_id is None:
                self._add(auction.seller_id, auction.cat_name, auction.tier, auction.amount, first_found=row[0])
                if auction.bidder_id is not None:
                    self._add_points(auction.bidder_id, auction.bid)
            else:
                self._add(auction.bidder_id, auction.cat_name, auction.tier, auction.amount)
                self._add_points(auction.seller_id, auction.bid)
        return auction

    def buy(self, user_id: int, cat_name: str, tier: str, price: int) -> int:
        """Spend points on a cat they don't have yet, or raise CantBuy and change nothing. Returns 1, their count of it.

        The purchase is saved, so /undopurchase can reverse it.
        """
        with self._db:
            paid = self._db.execute("UPDATE wallets SET points = points - ? WHERE user_id = ? AND points >= ?",
                                    (price, user_id, price))
            if paid.rowcount == 0 or self.has(user_id, cat_name):
                raise CantBuy(cat_name)
            self._db.execute("INSERT INTO purchases (user_id, bought_at, cat_name, price) VALUES (?, ?, ?, ?)",
                             (user_id, datetime.now(timezone.utc).isoformat(), cat_name, price))
            return self._add(user_id, cat_name, tier)

    def purchases(self, user_id: int, limit: int) -> list[Purchase]:
        """A user's newest shop purchases that haven't been undone, newest first."""
        rows = self._db.execute("SELECT id, bought_at, cat_name, price FROM purchases WHERE user_id = ? AND NOT undone "
                                "ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()
        return [Purchase(purchase_id, datetime.fromisoformat(bought_at), cat_name, price)
                for purchase_id, bought_at, cat_name, price in rows]

    def undo_purchase(self, purchase_id: int) -> tuple[Purchase, int]:
        """Take back a bought cat and return its price. Returns the purchase and the points they have now.

        Raises CantUndo and changes nothing if it was already undone, or if they don't have the cat anymore:
        otherwise someone could trade a shop cat away and still get their points back.
        """
        with self._db:
            row = self._db.execute("UPDATE purchases SET undone = 1 WHERE id = ? AND NOT undone "
                                   "RETURNING user_id, bought_at, cat_name, price", (purchase_id,)).fetchone()
            if row is None:
                raise CantUndo(purchase_id)
            user_id, bought_at, cat_name, price = row
            try:
                self._take(user_id, {cat_name: 1})
            except MissingCat as err:
                raise CantUndo(purchase_id) from err
            self._add_points(user_id, price)
            (points,) = self._db.execute("SELECT points FROM wallets WHERE user_id = ?", (user_id,)).fetchone()
        return Purchase(purchase_id, datetime.fromisoformat(bought_at), cat_name, price), points

    def give_points(self, user_id: int, points: int) -> None:
        """Add points to a user's wallet."""
        with self._db:
            self._add_points(user_id, points)

    def catfacts_today(self, user_id: int, today: date) -> int:
        """How many times a user has paid for /catfact today."""
        row = self._db.execute("SELECT uses FROM catfact_days WHERE user_id = ? AND day = ?",
                               (user_id, today.isoformat())).fetchone()
        return row[0] if row else 0

    def pay_for_catfact(self, user_id: int, today: date) -> int | None:
        """Take what a user's next /catfact costs and count it towards today, which can raise the price.

        Returns what they paid, or None (and takes nothing) if they don't have enough.
        """
        used = self.catfacts_today(user_id, today)
        cost = catfact_cost(used)
        with self._db:
            if not self._db.execute("UPDATE wallets SET points = points - ? WHERE user_id = ? AND points >= ?",
                                    (cost, user_id, cost)).rowcount:
                return None
            self._db.execute("INSERT OR REPLACE INTO catfact_days (user_id, day, uses) VALUES (?, ?, ?)",
                             (user_id, today.isoformat(), used + 1))
        return cost

    def refund_catfact(self, user_id: int, today: date, paid: int) -> None:
        """Give back what a user paid for a /catfact that had no cat to show, and don't count it towards today."""
        with self._db:
            self._add_points(user_id, paid)
            self._db.execute("UPDATE catfact_days SET uses = uses - 1 WHERE user_id = ? AND day = ?",
                             (user_id, today.isoformat()))

    def check_in(self, user_id: int, today: date) -> int | None:
        """Count today towards a user's /dailycatpoints streak and add its points.

        Returns how many days in a row it's been, or None if today already counted.
        """
        row = self._db.execute("SELECT streak, last_day FROM wallets WHERE user_id = ?", (user_id,)).fetchone()
        streak, last_day = row or (0, None)
        if last_day is not None and last_day >= today.isoformat():
            return None
        streak = streak + 1 if last_day == (today - timedelta(days=1)).isoformat() else 1
        with self._db:
            self._add_points(user_id, streak_points(streak))
            self._db.execute("UPDATE wallets SET streak = ?, last_day = ? WHERE user_id = ?",
                             (streak, today.isoformat(), user_id))
        return streak

    def meow(self, user_id: int, now: datetime) -> Meow:
        """Use one of a user's /meows for today and add its points, unless they've used them all or have to wait."""
        today = cat_day(now).isoformat()
        with self._db:
            row = self._db.execute("SELECT day, uses, last_at FROM meows WHERE user_id = ?", (user_id,)).fetchone()
            day, uses, last_at = row or (today, 0, None)
            if day != today:
                uses = 0
            next_at = datetime.fromisoformat(last_at) + MEOW_COOLDOWN if last_at else now
            worked = uses < MEOWS_PER_DAY and next_at <= now
            if worked:
                uses += 1
                next_at = now + MEOW_COOLDOWN
                self._db.execute("INSERT OR REPLACE INTO meows (user_id, day, uses, last_at) VALUES (?, ?, ?, ?)",
                                 (user_id, today, uses, now.isoformat()))
                self._add_points(user_id, MEOW_POINTS)
        if uses >= MEOWS_PER_DAY:
            next_at = max(next_at, next_cat_day(now))
        return Meow(worked, uses, next_at)

    def wallet(self, user_id: int, today: date) -> Wallet:
        """A user's points and current streak (0 if they missed a day)."""
        row = self._db.execute("SELECT points, streak, last_day FROM wallets WHERE user_id = ?", (user_id,)).fetchone()
        points, streak, last_day = row or (0, 0, None)
        kept = last_day is not None and last_day >= (today - timedelta(days=1)).isoformat()
        return Wallet(points, streak if kept else 0)

    def points_leaderboard(self) -> list[tuple[int, int]]:
        """Everyone with points as (user ID, points), most points first. Balances below zero rank last."""
        return self._db.execute(
            "SELECT user_id, points FROM wallets WHERE points != 0 ORDER BY points DESC, user_id").fetchall()

    def catfact_uses(self, user_id: int) -> int:
        """How many cats a user has caught with /catfact."""
        row = self._db.execute("SELECT uses FROM catfact_uses WHERE user_id = ?", (user_id,)).fetchone()
        return row[0] if row else 0

    def claim_catfact_bonuses(self, user_id: int) -> list[tuple[int, int]]:
        """Pay the /catfact bonuses a user has reached but not had yet, and return them as (uses, points)."""
        with self._db:
            row = self._db.execute("SELECT uses, bonus_at FROM catfact_uses WHERE user_id = ?", (user_id,)).fetchone()
            uses, bonus_at = row or (0, 0)
            bonuses = [(goal, points) for goal, points in CATFACT_BONUSES.items() if bonus_at < goal <= uses]
            if bonuses:
                self._add_points(user_id, sum(points for _, points in bonuses))
                self._db.execute("UPDATE catfact_uses SET bonus_at = ? WHERE user_id = ?", (uses, user_id))
        return bonuses

    def _take_spares(self, user_id: int, cats: Mapping[str, int]) -> None:
        """Take cats away, always leaving one of each. Call it inside `with self._db`."""
        for name, amount in cats.items():
            taken = self._db.execute(
                "UPDATE found_cats SET count = count - ? WHERE user_id = ? AND cat_name = ? AND count > ?",
                (amount, user_id, name, amount))
            if taken.rowcount == 0:
                raise NotEnoughSpares(name)

    def _add_points(self, user_id: int, points: int) -> None:
        """Add points. Call it inside `with self._db`."""
        self._db.execute("INSERT INTO wallets (user_id, points) VALUES (?, ?) "
                         "ON CONFLICT (user_id) DO UPDATE SET points = points + excluded.points", (user_id, points))

    def _add(self, user_id: int, cat_name: str, tier: str, amount: int = 1, first_found: str | None = None) -> int:
        """Add a cat (or several of it) and return the new count. Call it inside `with self._db`.

        `first_found` is for a cat they had before; otherwise it's now.
        """
        (count,) = self._db.execute("""
            INSERT INTO found_cats (user_id, cat_name, tier, count, first_found)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (user_id, cat_name) DO UPDATE SET count = count + excluded.count,
                                                          first_found = MIN(first_found, excluded.first_found)
            RETURNING count
        """, (user_id, cat_name, tier, amount, first_found or datetime.now(timezone.utc).isoformat())).fetchone()
        return count

    def collection(self, user_id: int) -> list[FoundCat]:
        """Every cat a user has: special cats first, then custom cats rarest first, then breeds A-Z."""
        rows = self._db.execute(
            "SELECT cat_name, tier, count FROM found_cats WHERE user_id = ?", (user_id,)).fetchall()
        cats = [FoundCat(*row) for row in rows]
        cats.sort(key=lambda cat: (cat_rarity(cat.name, cat.tier), cat.name.lower()))
        return cats

    def different_count(self, user_id: int) -> int:
        """How many different cats a user has (special cats included)."""
        (count,) = self._db.execute(
            "SELECT COUNT(*) FROM found_cats WHERE user_id = ?", (user_id,)).fetchone()
        return count

    def leaderboard(self) -> list[LeaderboardEntry]:
        """Everyone with a cat, most different cats first. Ties go to the rarer collection: most different
        legendaries, then epics, then rares, then uncommons; if those are equal, whoever got there first.

        Repeats don't count, and special cats (given, not rolled) only count as different cats.
        "Got there" is when they found their newest different cat, so if two people have every cat,
        the one who completed the collection first ranks higher.

        The bot itself is left out, because it's given every cat (see TetrisBot.give_itself_every_cat).
        """
        rows = self._db.execute("""
            SELECT user_id,
                   COUNT(*),
                   SUM(tier != 'common'),
                   COALESCE((SELECT uses FROM catfact_uses WHERE user_id = found_cats.user_id), 0),
                   SUM(tier = 'legendary') AS legendary,
                   SUM(tier = 'epic') AS epic,
                   SUM(tier = 'rare') AS rare,
                   SUM(tier = 'uncommon') AS uncommon
            FROM found_cats
            WHERE user_id != ?
            GROUP BY user_id
            ORDER BY COUNT(*) DESC, legendary DESC, epic DESC, rare DESC, uncommon DESC,
                     MAX(first_found), user_id  -- timestamps are all UTC ISO text, so they sort by time
        """, (TETRISBOT_USER_ID,)).fetchall()
        return [LeaderboardEntry(*row) for row in rows]

    def rank(self, user_id: int) -> int | None:
        """A user's place on the leaderboard (1 is the top), or None if they have no cats."""
        return next((place for place, entry in enumerate(self.leaderboard(), start=1)
                     if entry.user_id == user_id), None)

    def find(self, user_id: int, cat_name: str) -> FoundCatDetail | None:
        """One cat from a user's collection, or None if they don't have it."""
        row = self._db.execute(
            "SELECT tier, count, first_found FROM found_cats WHERE user_id = ? AND cat_name = ?",
            (user_id, cat_name)).fetchone()
        if row is None:
            return None
        tier, count, first_found = row
        return FoundCatDetail(tier, count, datetime.fromisoformat(first_found))

    def has(self, user_id: int, cat_name: str) -> bool:
        """True if the user already has this cat."""
        return self._db.execute(
            "SELECT 1 FROM found_cats WHERE user_id = ? AND cat_name = ?", (user_id, cat_name)
        ).fetchone() is not None

    def close(self) -> None:
        """Close the database."""
        self._db.close()
