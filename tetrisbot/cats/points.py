"""Cat points: what duplicate cats sell for, and the daily /catfact streak."""
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone, tzinfo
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

# The first /catfact of the day gives STREAK_POINTS x how many days in a row it's been, up to STREAK_MAX_DAYS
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
    except ZoneInfoNotFoundError:  # Windows has no time zone list; there, summer days change at 1 AM
        return timezone(timedelta(hours=-5), "EST")


EASTERN = _eastern()


def sell_value(name: str, tier: str) -> int:
    """How many points one of this cat sells for."""
    return round(SELL_VALUE[tier] / cat_weight(name))


def sale_total(cats: Mapping[str, int], tiers: Mapping[str, str]) -> int:
    """What a pile of cats (cat -> how many) sells for. `tiers` is cat -> tier."""
    return sum(sell_value(name, tiers[name]) * count for name, count in cats.items())


def cat_day(moment: datetime) -> date:
    """Which day a (timezone-aware) moment counts as for the streak. Days change at midnight Eastern."""
    return moment.astimezone(EASTERN).date()


def streak_points(streak: int) -> int:
    """The points for the first /catfact of the day, on this day of a streak."""
    return STREAK_POINTS * min(streak, STREAK_MAX_DAYS)


def next_bonus(uses: int) -> tuple[int, int] | None:
    """The next /catfact bonus as (uses, points), or None if they've had them all."""
    return next(((goal, points) for goal, points in CATFACT_BONUSES.items() if goal > uses), None)
