"""Checks on the real cat list. New cats are covered automatically; there's nothing to update here."""
from collections import Counter

import pytest

from tetrisbot.cats.catalog import CUSTOM_CATS, TIERS, CustomCat
from tetrisbot.cats.embeds import FIELD_LIMIT, catalog_embed
from tetrisbot.config import ASSETS_DIR


@pytest.mark.parametrize("cat", CUSTOM_CATS, ids=lambda cat: cat["name"])
def test_cat_entry_is_valid(cat: CustomCat):
    assert cat["tier"] in TIERS
    # Compare with the folder's listing so capital letters matter on every computer, like on the server
    assert cat["photo"] in {path.name for path in ASSETS_DIR.iterdir()}, "picture isn't in assets/"
    assert cat["facts"] and all(0 < len(fact) <= FIELD_LIMIT for fact in cat["facts"])
    assert cat.get("weight", 1) > 0


@pytest.mark.parametrize("key", ["name", "photo"])
def test_no_two_cats_share(key: str):
    """A shared picture usually means an entry was copied and its photo wasn't changed."""
    assert [value for value, count in Counter(cat[key] for cat in CUSTOM_CATS).items() if count > 1] == []


def test_full_catalog_fits_in_one_message():
    embed = catalog_embed("Alice", {cat["name"] for cat in CUSTOM_CATS},
                          frozenset(f"Breed number {n:03d}" for n in range(118)))
    assert len(embed) <= 6000  # Discord's limit for a whole embed
