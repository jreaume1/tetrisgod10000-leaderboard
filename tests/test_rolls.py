"""Tests for custom cat odds and rolling."""
import logging
import random
from collections import Counter
from math import isclose

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME, CUSTOM_CATS, TIER_CHANCE, CustomCat
from tetrisbot.cats.rolls import (
    CAT_CHANCE_BY_NAME,
    CAT_CHANCES,
    build_cat_chances,
    cat_rarity,
    missing_photos,
    roll_custom_cat,
)


def test_tier_odds_are_a_little_better_than_cs2():
    totals = Counter()
    for cat, chance in CAT_CHANCES:
        totals[cat["tier"]] += chance
    for tier, chance in TIER_CHANCE.items():
        assert isclose(totals[tier], chance), tier
    cs2 = {"uncommon": 0.1598, "rare": 0.032, "epic": 0.0064, "legendary": 0.0026}
    assert all(1.05 < totals[tier] / chance < 1.2 for tier, chance in cs2.items()), totals


def test_weights_split_a_tier(sample_cats):
    """Pingus has weight 0.5, so it's half as likely as Mei Mei; together they make up the legendary odds."""
    chances = {cat["name"]: chance for cat, chance in build_cat_chances(sample_cats, TIER_CHANCE)}
    assert isclose(chances["Snow Leopard Mei Mei"], TIER_CHANCE["legendary"] * 2 / 3)
    assert isclose(chances["Pingus"], TIER_CHANCE["legendary"] / 3)


def test_adding_a_cat_keeps_tier_odds():
    newcomer: CustomCat = {"name": "Newcomer", "tier": "uncommon", "title": "", "photo": "n.jpg", "facts": ["n"]}
    chances = dict((cat["name"], chance) for cat, chance in build_cat_chances([*CUSTOM_CATS, newcomer], TIER_CHANCE))
    uncommon = [name for name, _ in chances.items() if CUSTOM_CAT_BY_NAME.get(name, newcomer)["tier"] == "uncommon"]
    assert isclose(sum(chances[name] for name in uncommon), TIER_CHANCE["uncommon"])
    assert chances["Pingus"] == CAT_CHANCE_BY_NAME["Pingus"]


def test_weighted_cats_are_rarer_than_their_tier():
    """Cats with a low weight (Pingus and the hidden cats) are the hard ones to find in their tier."""
    for cat, chance in CAT_CHANCES:
        if "weight" in cat:
            others = [c for other, c in CAT_CHANCES if other["tier"] == cat["tier"] and "weight" not in other]
            assert chance < min(others), cat["name"]


def test_tiers_get_rarer():
    """Each tier as a whole is rarer than the tier below it."""
    order = ["uncommon", "rare", "epic", "legendary"]
    for lower, higher in zip(order, order[1:]):
        assert TIER_CHANCE[higher] < TIER_CHANCE[lower], (lower, higher)


def test_special_cats_never_roll():
    assert all(cat["tier"] != "special" for cat, _ in CAT_CHANCES)


def test_roll_distribution():
    rng = random.Random(1)
    rolls = Counter((roll_custom_cat(rng) or {"name": None})["name"] for _ in range(300_000))
    assert rolls["Beta Cat"] == 0
    expected = 300_000 * CAT_CHANCE_BY_NAME["Pingus"]
    assert abs(rolls["Pingus"] - expected) < 5 * expected ** 0.5  # within 5 standard deviations


def test_over_budget_warns(caplog):
    greedy: CustomCat = {"name": "Greedy", "tier": "rare", "title": "", "photo": "x.jpg", "facts": ["x"]}
    starved: CustomCat = {"name": "Starved", "tier": "epic", "title": "", "photo": "y.jpg", "facts": ["y"]}
    with caplog.at_level(logging.WARNING):
        build_cat_chances([greedy, starved], {"rare": 0.8, "epic": 0.5})
    assert "can't be rolled" in caplog.text


def test_cat_rarity_order():
    assert (cat_rarity("Beta Cat", "special") == 0.0
            < cat_rarity("Pingus", "legendary")
            < cat_rarity("Sonion", "uncommon")
            < cat_rarity("Bombay", "common") == 1.0)


def test_missing_photos(tmp_path):
    (tmp_path / "pingus.jpg").write_bytes(b"x")
    cats = [CUSTOM_CAT_BY_NAME["Pingus"], CUSTOM_CAT_BY_NAME["Slungus"]]
    assert [cat["name"] for cat in missing_photos(cats, tmp_path)] == ["Slungus"]
