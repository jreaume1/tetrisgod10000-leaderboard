"""Tests for how cat messages look."""
from datetime import datetime, timezone

import pytest

from tetrisbot.cats.catalog import CUSTOM_CAT_BY_NAME
from tetrisbot.cats.embeds import (
    breed_cat_embed,
    collection_footer,
    custom_cat_embed,
    found_text,
    inventory_embed,
    split_field,
)
from tetrisbot.cats.inventory import FoundCat
from tetrisbot.config import ASSETS_DIR

pytestmark = pytest.mark.usefixtures("sample_cats")  # exact counts below are for these 12 cats


def test_custom_cat_embed_gif():
    embed, image = custom_cat_embed(CUSTOM_CAT_BY_NAME["Beta Cat"], ASSETS_DIR)
    assert image.filename == "beta_cat.gif"
    assert embed.image.url == "attachment://beta_cat.gif"
    assert embed.title == "**Your cat: Beta Cat!**"
    assert embed.description == "💫 SPECIAL 💫"
    assert embed.fields[0].name == "Fun fact:"


def test_custom_cat_missing_photo_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        custom_cat_embed(CUSTOM_CAT_BY_NAME["Pingus"], tmp_path)


def test_breed_cat_embed():
    embed = breed_cat_embed("Bombay", "https://img/1.jpg", "A small panther.")
    assert (embed.title, embed.description, embed.image.url) == ("**Your cat: Bombay**", "⚪ COMMON", "https://img/1.jpg")
    assert [(f.name, f.value) for f in embed.fields] == [("Cat fun fact:", "A small panther.")]
    no_picture = breed_cat_embed("Bombay", None)
    assert no_picture.image.url is None
    assert [(f.name, f.value) for f in no_picture.fields] == [
        ("Picture:", "Couldn't get a picture of this breed right now.")]


def test_collection_footer_texts():
    assert collection_footer(1) == "You added a new cat to your collection!"
    assert collection_footer(3) == "You now have 3 of this cat"
    assert collection_footer(1, climbed_to=2) == (
        "You added a new cat to your collection!\n📈 You climbed to #2 on the cat leaderboard!")
    assert collection_footer(1, total=1) == "You added a new cat to your collection!\n🐱 You now have 1 cat!"
    assert collection_footer(1, climbed_to=2, total=5) == (
        "You added a new cat to your collection!\n🐱 You now have 5 cats!\n"
        "📈 You climbed to #2 on the cat leaderboard!")
    assert collection_footer(3, total=5) == "You now have 3 of this cat"


def test_found_text():
    first = datetime(2026, 12, 16, 6, 49, tzinfo=timezone.utc)
    assert found_text(1, first) == f"You have 1, first found on <t:{int(first.timestamp())}:D>"
    assert found_text(2, first).startswith("You have 2, first found")


def test_split_field_limit():
    lines = [f"Breed number {i} ×{i}" for i in range(118)]
    chunks = split_field(lines)
    assert len(chunks) > 1
    assert all(len(chunk) <= 1024 for chunk in chunks)
    assert "\n".join(chunks).split("\n") == lines


SPECIAL_TO_GET = """❌ Auction Cat: start an auction with /catauction, or bid on one
❌ Seller Cat: sell a cat with /sellcats
❌ Marketplace Cat: buy a cat from /catshop
❌ Trader Cat: trade with someone using /cattrade"""


def test_inventory_embed_header():
    cats = [FoundCat("Beta Cat", "special", 1), FoundCat("Pingus", "legendary", 2), FoundCat("Bombay", "common", 1)]
    embed = inventory_embed("Alice", cats)
    assert embed.title == "Alice's cats"
    assert embed.description == "Famous cats found: **1/12** (+1 bonus)"  # special cats are a bonus
    assert [(f.name, f.value) for f in embed.fields] == [
        ("💫 SPECIAL 💫", "Beta Cat ×1"), ("✨ LEGENDARY ✨", "Pingus ×2"), ("⚪ COMMON", "Bombay ×1")]


def test_inventory_embed_shop_cats(monkeypatch):
    from tetrisbot.cats import embeds
    monkeypatch.setattr(embeds, "SHOP_CATS", [{"name": "Knife Cat"}, {"name": "Lava Cat"}])
    bombay = FoundCat("Bombay", "common", 1)
    none_yet = inventory_embed("Alice", [bombay])
    assert (none_yet.fields[0].name, none_yet.fields[0].value) == (
        "🛒 SHOP CAT 🛒 (0/2)", "None yet. You can buy some in /catshop!")
    bought = inventory_embed("Alice", [FoundCat("Knife Cat", "shop", 1), bombay])
    assert (bought.fields[0].name, bought.fields[0].value) == ("🛒 SHOP CAT 🛒 (1/2)", "Knife Cat ×1")
    assert "❌" not in str(bought.to_dict())  # only the catalog lists cats they don't have
    catalog = embeds.catalog_embed("Alice", {"Knife Cat", "Seller Cat"}, frozenset({"Bombay"}))
    assert catalog.description == "**0/13** cats found (+1 bonus) and **1/2** shop cats bought"
    assert [f.name for f in catalog.fields[-2:]] == ["⚪ COMMON (0/1)", "🛒 SHOP CAT 🛒 (1/2)"]  # shop cats come last


def test_inventory_embed_header_without_special_cats():
    embed = inventory_embed("Alice", [FoundCat("Pingus", "legendary", 1)])
    assert embed.description == "Famous cats found: **1/12**"


def test_inventory_embed_many_breeds_continues():
    cats = [FoundCat(f"Breed number {i:03d}", "common", 1) for i in range(118)]
    embed = inventory_embed("Alice", cats)
    assert [f.name for f in embed.fields[:2]] == ["⚪ COMMON", "\u200b"]  # no repeated heading
    assert sum(len(f.value.split("\n")) for f in embed.fields) == 118
    assert len(embed) <= 6000


def test_catalog_only_missing_lists_by_tier():
    from tetrisbot.cats.embeds import catalog_embed
    owned = {"Pingus", "Sonion", "Bombay"}
    embed = catalog_embed("Alice", owned, frozenset({"Bombay", "Siamese", "Abyssinian"}), only_missing=True)
    assert embed.title == "Alice's missing cats"
    assert embed.description == "**12 cats missing**: 10 of 12 famous cats and 2 of 3 common breeds"
    fields = {f.name: f.value for f in embed.fields}
    assert list(fields)[0] == "✨ LEGENDARY ✨ (1)"
    assert fields["✨ LEGENDARY ✨ (1)"] == "Snow Leopard Mei Mei"
    assert fields["🟢 UNCOMMON (1)"] == "Monty"
    assert fields["⚪ COMMON (2)"] == "Abyssinian\nSiamese"
    assert all("Beta Cat" not in value for value in fields.values())  # special cats can't be found


def test_catalog_only_missing_one_cat_and_long_lists():
    from tetrisbot.cats.embeds import catalog_embed
    from tetrisbot.cats.rolls import ROLLABLE_NAMES
    one_left = catalog_embed("Alice", set(ROLLABLE_NAMES), frozenset({"Bombay"}), only_missing=True)
    assert one_left.description == "**1 cat missing**: 0 of 12 famous cats and 1 of 1 common breeds"
    many = catalog_embed("Alice", set(ROLLABLE_NAMES), frozenset(f"Breed number {n:03d}" for n in range(118)),
                         only_missing=True)
    assert [f.name for f in many.fields][:2] == ["⚪ COMMON (118)", "⚪ COMMON (cont.)"]
    assert all(len(f.value) <= 1024 for f in many.fields)


def test_catalog_only_missing_without_breed_list():
    from tetrisbot.cats.embeds import catalog_embed
    embed = catalog_embed("Alice", set(), None, only_missing=True)
    assert embed.description == "**12 cats missing**: 12 of 12 famous cats (couldn't count the common breeds right now)"
    assert embed.fields[-1].name == "⚪ COMMON"
    assert embed.fields[-1].value == "Couldn't get the breed list right now."


def test_leaderboard_embed_top_and_own_rank():
    from tetrisbot.cats.embeds import leaderboard_embed
    from tetrisbot.cats.inventory import LeaderboardEntry
    entries = [LeaderboardEntry(user_id=n, different=30 - n, custom=1, caught=40 - n) for n in range(1, 13)]
    embed = leaderboard_embed(entries, viewer_id=12)
    lines = embed.description.split("\n")
    assert embed.title == "🏆 Cat leaderboard"
    assert len(lines) == 10
    assert lines[0] == "🥇 <@1>: **29** cats, used /catfact 39 times"
    assert lines[2].startswith("🥉 <@3>")
    assert lines[3].startswith("4. <@4>")
    assert embed.footer.text == "Page 1 of 2 · You're #12 with 18 cats"
    assert leaderboard_embed(entries, viewer_id=2).footer.text == "Page 1 of 2"  # already on the board
    assert leaderboard_embed(entries[:10], viewer_id=2).footer.text is None  # one page: no page number
    assert leaderboard_embed(entries[:10], viewer_id=99).footer.text == "You haven't found any cats yet. Try /catfact!"


def test_leaderboard_embed_later_page():
    from tetrisbot.cats.embeds import leaderboard_embed
    from tetrisbot.cats.inventory import LeaderboardEntry
    entries = [LeaderboardEntry(user_id=n, different=30 - n, custom=1, caught=40 - n) for n in range(1, 24)]
    embed = leaderboard_embed(entries, viewer_id=1, page=3)
    lines = embed.description.split("\n")
    assert len(lines) == 3
    assert lines[0].startswith("21. <@21>")
    assert embed.footer.text == "Page 3 of 3 · You're #1 with 29 cats"
    # The viewer is on the page shown, so only the page number
    assert leaderboard_embed(entries, viewer_id=12, page=2).footer.text == "Page 2 of 3"
    assert leaderboard_embed(entries, viewer_id=99, page=2).footer.text == (
        "Page 2 of 3 · You haven't found any cats yet. Try /catfact!")


def test_leaderboard_page_count():
    from tetrisbot.cats.embeds import leaderboard_page_count
    assert [leaderboard_page_count(n) for n in (0, 1, 10, 11, 20, 21)] == [1, 1, 1, 2, 2, 3]


def test_leaderboard_embed_singular():
    from tetrisbot.cats.embeds import leaderboard_embed
    from tetrisbot.cats.inventory import LeaderboardEntry
    embed = leaderboard_embed([LeaderboardEntry(user_id=5, different=1, custom=0, caught=1)], viewer_id=5)
    assert embed.description == "🥇 <@5>: **1** cat, used /catfact 1 time"


def test_leaderboard_embed_hides_tier_counts():
    from tetrisbot.cats.embeds import leaderboard_embed
    from tetrisbot.cats.inventory import LeaderboardEntry
    entry = LeaderboardEntry(user_id=5, different=12, custom=6, caught=40, legendary=1, epic=2, uncommon=3)
    assert leaderboard_embed([entry], viewer_id=5).description == (
        "🥇 <@5>: **12** cats, used /catfact 40 times")


def test_leaderboard_embed_zero_uses_is_plural():
    from tetrisbot.cats.embeds import leaderboard_embed
    from tetrisbot.cats.inventory import LeaderboardEntry
    embed = leaderboard_embed([LeaderboardEntry(user_id=5, different=2, custom=0, caught=0)], viewer_id=5)
    assert embed.description.endswith(", used /catfact 0 times")


def test_catalog_only_missing_hides_secret_cats():
    from tetrisbot.cats.embeds import catalog_embed
    embed = catalog_embed("Alice", set(), frozenset(), only_missing=True)
    fields = {f.name: f.value for f in embed.fields}
    everything = "\n".join(fields.values())
    assert "Slungus" not in everything and "EVUL FROG" not in everything
    # Still shown (and counted) in their tier, after the named cats
    assert fields["🟣 EPIC (4)"].split("\n")[-1] == "???"
    assert fields["🔵 RARE (4)"].split("\n")[-1] == "???"
    assert embed.description.startswith("**12 cats missing**: 12 of 12 famous cats")


def test_catalog_only_missing_hidden_cat_gone_once_caught():
    from tetrisbot.cats.embeds import catalog_embed
    fields = {f.name: f.value for f in catalog_embed("Alice", {"Slungus"}, frozenset(), only_missing=True).fields}
    assert "???" not in fields["🟣 EPIC (3)"]


def test_slungus_and_evul_frog_are_hidden():
    assert all(CUSTOM_CAT_BY_NAME[name].get("hidden") for name in ("EVUL FROG", "Slungus"))


def test_catalog_embed_marks_caught_and_not():
    from tetrisbot.cats.embeds import catalog_embed
    embed = catalog_embed("Alice", {"Pingus", "Bombay"}, frozenset({"Bombay", "Siamese", "Abyssinian"}))
    assert embed.title == "Alice's cat catalog"
    assert embed.description == "**2/15** cats found"  # famous cats and breeds together
    fields = {f.name: f.value for f in embed.fields}
    assert fields["⚪ COMMON (1/3)"] == "❌ Abyssinian\n✅ Bombay\n❌ Siamese"
    assert "✅ Pingus" in "\n".join(fields.values())
    assert all("Beta Cat" not in value for value in fields.values())  # special cats only show once you have them


def test_catalog_pages(monkeypatch):
    from tetrisbot.cats import embeds
    breeds = frozenset(f"Breed number {n:03d}" for n in range(70))
    assert len(embeds.catalog_pages(embeds.catalog_embed("Alice", set(), breeds))) == 1  # no pages until it needs them
    monkeypatch.setattr(embeds, "SHOP_CATS", [{"name": f"Shop cat number {n:03d}"} for n in range(200)])
    catalog = embeds.catalog_embed("Alice", set(), breeds)
    pages = embeds.catalog_pages(catalog)
    assert len(catalog) > 6000 and all(len(page) < 6000 for page in pages)
    assert [field.value for page in pages for field in page.fields] == [field.value for field in catalog.fields]
    assert pages[0].footer.text == f"Page 1 of {len(pages)} · /catalog only_missing:False page:2 for more"
    assert pages[-1].footer.text == f"Page {len(pages)} of {len(pages)}" and pages[-1].title == catalog.title


def test_catalog_embed_hidden_cats():
    from tetrisbot.cats.embeds import catalog_embed
    fields = {f.name: f.value for f in catalog_embed("Alice", set(), frozenset()).fields}
    assert fields["🟣 EPIC (0/4)"].split("\n")[-1] == "❌ ???"
    assert "Slungus" not in "\n".join(fields.values())
    fields = {f.name: f.value for f in catalog_embed("Alice", {"Slungus"}, frozenset()).fields}
    assert fields["🟣 EPIC (1/4)"].split("\n")[-1] == "✅ Slungus"


def test_catalog_embed_without_breed_list_and_long_lists():
    from tetrisbot.cats.embeds import catalog_embed
    embed = catalog_embed("Alice", set(), None)
    assert embed.description == (
        "**0/12** cats found\n(Couldn't get the common breeds right now, so they aren't counted.)")
    assert (embed.fields[-1].name, embed.fields[-1].value) == ("⚪ COMMON", "Couldn't get the breed list right now.")
    many = catalog_embed("Alice", set(), frozenset(f"Breed number {n:03d}" for n in range(118)))
    assert "⚪ COMMON (cont.)" in [f.name for f in many.fields]
    assert all(len(f.value) <= 1024 for f in many.fields)
    assert len(many) <= 6000  # Discord's limit for a whole embed


def test_catalog_lists_limited_edition_cats_only_when_owned():
    from tetrisbot.cats.embeds import catalog_embed
    without = catalog_embed("Alice", {"Pingus"}, frozenset({"Bombay"}))
    assert (without.fields[0].name, without.fields[0].value) == ("💫 SPECIAL 💫 (0/4)", SPECIAL_TO_GET)
    assert without.description == "**1/13** cats found"
    given = catalog_embed("Alice", {"Pingus", "Beta Cat"}, frozenset({"Bombay"}))
    assert (given.fields[0].name, given.fields[0].value) == ("💫 SPECIAL 💫 (1/5)", f"✅ Beta Cat\n{SPECIAL_TO_GET}")
    assert given.description == "**1/13** cats found (+1 bonus)"
    missing = catalog_embed("Alice", {"Beta Cat"}, frozenset({"Bombay"}), only_missing=True)
    assert all("SPECIAL" not in f.name and "Beta Cat" not in f.value for f in missing.fields)


def test_catalog_shows_locked_tiers(sample_cats):
    from tetrisbot.cats.embeds import catalog_embed

    def headings(uses):
        return [field.name for field in catalog_embed("Alice", set(), frozenset(), uses=uses).fields]
    assert "✨ LEGENDARY ✨ (0/2) · 🔒 12/50 catfacts" in headings(12)
    assert "✨ LEGENDARY ✨ (0/2)" in headings(50)
