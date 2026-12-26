"""Cat points: what duplicate cats sell for, what /catfact costs, and the /dailycatpoints streak."""
import math
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from tetrisbot.cats.catalog import cat_weight

# What one duplicate sells for. Cats with a low "weight" are worth more: Pingus (0.5) sells for double.
# Keep a trade-up's cats worth more than the cat it gives, or trading up becomes a way to make points.
SELL_VALUE: dict[str, int] = {
    "common":    25,
    "uncommon":  100,
    "rare":      300,
    "epic":      1000,
    "legendary": 2500,
}

# What each /catfact costs, and after how many in a day the price doubles (and doubles again, until the day changes).
# It gives about 19 back on average (CATFACT_POINTS), and selling duplicates more than covers the rest. So someone who
# plays for half an hour a day (20, with the wait between them) never pays more, but someone who spams it all day runs out
CATFACT_COST = 25
CATFACT_DOUBLES_EVERY = 20

# What each /meow gives, so anyone who runs out can get back to /catfact, how many they get a day, and how long they
# have to wait between two of them, even if the day changes in between
MEOW_POINTS = 5 * CATFACT_COST
MEOWS_PER_DAY = 3
MEOW_COOLDOWN = timedelta(hours=1)

# Every /catfact also gives points, picked at random between these two numbers (both included) for the tier of the cat
# it landed on. That averages about 19 a use, on top of what the cats themselves sell for. The rarest ones give enough
# for a shop cat right away, because a new cat can't be sold. Keep the average below CATFACT_COST
CATFACT_POINTS: dict[str, tuple[int, int]] = {
    "common":    (5, 10),
    "uncommon":  (15, 25),
    "rare":      (75, 125),
    "epic":      (300, 500),
    "legendary": (1000, 1500),
}

# /dailycatpoints gives STREAK_POINTS x how many days in a row it's been, up to STREAK_MAX_DAYS
STREAK_POINTS = 25
STREAK_MAX_DAYS = 7

# One-time bonuses for using /catfact this many times: uses -> points. Together they add about a fifth to what
# 1,000 uses earn from selling duplicates, and each one is worth at least as much per use as the one before it
CATFACT_BONUSES: dict[int, int] = {
    25:   100,
    50:   200,
    100:  500,
    250:  1500,
    500:  2500,
    750:  3000,
    1000: 5000,
}


def _eastern() -> tzinfo:
    try:
        return ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:  # Windows has no time zone list; there, summer times are an hour off
        return timezone(timedelta(hours=-5), "EST")


EASTERN = _eastern()  # for showing times to mods


def sell_value(name: str, tier: str) -> int:
    """How many points one of this cat sells for."""
    return round(SELL_VALUE[tier] / cat_weight(name))


def sale_total(cats: Mapping[str, int], tiers: Mapping[str, str]) -> int:
    """What a pile of cats (cat -> how many) sells for. `tiers` is cat -> tier."""
    return sum(sell_value(name, tiers[name]) * count for name, count in cats.items())


def cat_day(moment: datetime) -> date:
    """Which day a (timezone-aware) moment counts as for /dailycatpoints and /meow. Days change at midnight UTC."""
    return moment.astimezone(timezone.utc).date()


def next_cat_day(moment: datetime) -> datetime:
    """When the day after this moment starts: the next midnight UTC."""
    return datetime.combine(cat_day(moment) + timedelta(days=1), time(), timezone.utc)


def meows_left(uses: int, next_at: datetime, now: datetime) -> int:
    """How many more times someone can /meow today, after using it this many times and with the next one at `next_at`.

    Late in the day that's fewer than they have left, because of the wait between them.
    """
    fit = math.ceil((next_cat_day(now) - next_at) / MEOW_COOLDOWN)  # 0 or less if the next one is tomorrow
    return max(0, min(MEOWS_PER_DAY - uses, fit))


def wait_text(wait: timedelta) -> str:
    """'3 hours and 12 minutes', rounded up to the next minute."""
    hours, minutes = divmod(max(1, math.ceil(wait.total_seconds() / 60)), 60)
    parts = [f"{count} {unit}{'s' if count != 1 else ''}" for count, unit in ((hours, "hour"), (minutes, "minute")) if count]
    return " and ".join(parts)


def catfact_cost(used_today: int) -> int:
    """What the next /catfact costs someone who has already used it this many times today."""
    return CATFACT_COST * 2 ** (used_today // CATFACT_DOUBLES_EVERY)


def streak_points(streak: int) -> int:
    """The points /dailycatpoints gives on this day of a streak."""
    return STREAK_POINTS * min(streak, STREAK_MAX_DAYS)


def next_bonus(uses: int) -> tuple[int, int] | None:
    """The next /catfact bonus as (uses, points), or None if they've had them all."""
    return next(((goal, points) for goal, points in CATFACT_BONUSES.items() if goal > uses), None)
