"""Working out each custom cat's odds, and rolling for one."""
import logging
import random
from collections.abc import Iterable, Mapping
from pathlib import Path

from tetrisbot.cats.catalog import CUSTOM_CATS, TIER_CHANCE, TIER_USES_NEEDED, CustomCat

log = logging.getLogger(__name__)


def build_cat_chances(cats: Iterable[CustomCat], tier_chance: Mapping[str, float]) -> list[tuple[CustomCat, float]]:
    """Work out each cat's chance: its tier's chance, shared between the tier's cats by "weight" (default 1).

    Like a CS2 case: the roll picks a tier, then a cat in it. Cats in tiers without a chance
    (like "special") are left out, so they can never be rolled.
    If the chances add up to more than 1, the cats at the end of the list can't be rolled (or get less
    than their chance), so that's logged.
    """
    rollable = [cat for cat in cats if cat["tier"] in tier_chance]
    tier_weight: dict[str, float] = {}
    for cat in rollable:
        tier_weight[cat["tier"]] = tier_weight.get(cat["tier"], 0.0) + cat.get("weight", 1.0)
    cat_chances = [(cat, tier_chance[cat["tier"]] * cat.get("weight", 1.0) / tier_weight[cat["tier"]])
                   for cat in rollable]
    total = sum(chance for _, chance in cat_chances)
    if total > 1:
        log.warning("Custom cat chances add up to %.3f, more than 1; some cats can't be rolled", total)
    return cat_chances


CAT_CHANCES: list[tuple[CustomCat, float]] = build_cat_chances(CUSTOM_CATS, TIER_CHANCE)
CAT_CHANCE_BY_NAME: dict[str, float] = {cat["name"]: chance for cat, chance in CAT_CHANCES}
# Custom cats /catfact can roll (what "Famous cats found" counts)
ROLLABLE_NAMES: frozenset[str] = frozenset(CAT_CHANCE_BY_NAME)


def roll_custom_cat(rng: random.Random | None = None) -> CustomCat | None:
    """Return a custom cat if this /catfact hits one of their chances, otherwise None."""
    roll = (rng or random).random()
    for cat, chance in CAT_CHANCES:
        if roll < chance:
            return cat
        roll -= chance
    return None


def unlocked(cat: CustomCat | None, uses: int) -> CustomCat | None:
    """The cat someone rolled, or None (a normal cat) if they haven't used /catfact enough times to get its tier."""
    return cat if cat and uses >= TIER_USES_NEEDED.get(cat["tier"], 0) else None


def cat_rarity(name: str, tier: str) -> float:
    """Sort key for collections: special cats first, then shop cats, then custom cats rarest first, then normal breeds."""
    if tier == "special":
        return 0.0
    if tier == "shop":
        return 1e-9  # rarer than any cat /catfact can roll
    return CAT_CHANCE_BY_NAME.get(name, 1.0)


def missing_photos(cats: Iterable[CustomCat], assets_dir: Path) -> list[CustomCat]:
    """Return the cats whose picture isn't in assets_dir."""
    return [cat for cat in cats if not (assets_dir / cat["photo"]).is_file()]
