"""Trade-up rules: swap duplicate cats of one tier for a random cat from the next, like a CS2 trade-up contract."""
import random
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from tetrisbot.cats.catalog import CustomCat, cat_weight
from tetrisbot.cats.inventory import FoundCat
from tetrisbot.cats.rolls import CAT_CHANCES, cat_rarity


class TradeUp(NamedTuple):
    """What a tier's cats can be traded for."""
    cost: int  # how many duplicates it takes
    reward_tier: str


# Commons cost the most because /catfact gives so many of them.
# There's no way up to legendary on purpose: Pingus and the other legendaries only come from /catfact.
TRADE_UPS: dict[str, TradeUp] = {
    "common":   TradeUp(20, "uncommon"),
    "uncommon": TradeUp(10, "rare"),
    "rare":     TradeUp(10, "epic"),
}


def spare_cats(cats: Iterable[FoundCat], tier: str) -> dict[str, int]:
    """How many of each cat in a tier can be traded (all but one), most spares first, then the easiest to find."""
    spares = [(cat.name, cat.count - 1) for cat in cats if cat.tier == tier and cat.count > 1]
    spares.sort(key=lambda item: (-item[1], -cat_rarity(item[0], tier), item[0].lower()))
    return dict(spares)


def auto_fill(spares: Mapping[str, int], amount: int, already_in: Mapping[str, int]) -> dict[str, int]:
    """Pick up to `amount` more cats to trade up, on top of the ones already in. Returns cat -> how many to add.

    It goes around in rounds, taking one of each cat before a second of any, so no cat is used up first. Cats
    they've already put in only get more once the others run out. Cats with a low "weight" (the rarer ones in
    their tier) are the last resort: they're only used when nothing else is left.
    """
    left = {name: count - already_in.get(name, 0) for name, count in spares.items()}
    order = {name: place for place, name in enumerate(spares)}  # most spares first
    added: dict[str, int] = {}
    for _ in range(amount):
        options = [name for name, count in left.items() if count > 0]
        if not options:
            break
        name = min(options, key=lambda name: (-cat_weight(name), name in already_in,
                                              already_in.get(name, 0) + added.get(name, 0), order[name]))
        left[name] -= 1
        added[name] = added.get(name, 0) + 1
    return added


def trade_up_odds(tier: str) -> list[tuple[CustomCat, float]]:
    """Each cat a trade-up from this tier can give, with its chance.

    The cats keep the shares they have in /catfact, so one with a low "weight" is just as hard to get here.
    """
    reward_tier = TRADE_UPS[tier].reward_tier
    in_tier = [(cat, chance) for cat, chance in CAT_CHANCES if cat["tier"] == reward_tier]
    total = sum(chance for _, chance in in_tier)
    return [(cat, chance / total) for cat, chance in in_tier]


def roll_trade_up(tier: str, rng: random.Random | None = None) -> CustomCat:
    """The random cat a trade-up from this tier gives."""
    cats, chances = zip(*trade_up_odds(tier))
    return (rng or random).choices(cats, weights=chances)[0]
