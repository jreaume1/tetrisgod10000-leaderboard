"""The Christmas 2026 gift: everyone who uses /catfact on Christmas Day gets Christmas Pingus."""
from datetime import datetime, timedelta, timezone

from tetrisbot.cats.catalog import SPECIAL_CATS

# No daylight saving in December
EASTERN = timezone(timedelta(hours=-5), "EST")
PACIFIC = timezone(timedelta(hours=-8), "PST")
# From midnight Eastern to the next midnight Pacific, so it covers all of Christmas Day from coast to coast
CHRISTMAS_START = datetime(2026, 12, 25, tzinfo=EASTERN)
CHRISTMAS_END = datetime(2026, 12, 26, tzinfo=PACIFIC)  # 3 AM Eastern
CHRISTMAS_CAT = SPECIAL_CATS["Christmas Pingus"]


def is_christmas(moment: datetime) -> bool:
    """True if this (timezone-aware) moment is on Christmas Day 2026 anywhere from the US East Coast to the West Coast."""
    return CHRISTMAS_START <= moment < CHRISTMAS_END
