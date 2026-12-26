"""Tests for the cat collection database."""
import sqlite3
from datetime import datetime, timezone

import pytest

from tetrisbot.cats.inventory import FoundCat, Inventory


@pytest.fixture
def inventory():
    inv = Inventory(":memory:")
    yield inv
    inv.close()


def test_record_counts(inventory):
    assert inventory.record(1, "Bombay", "common") == 1
    assert inventory.record(1, "Bombay", "common") == 2


def test_collection_sorted(inventory):
    for name, tier in [("Siamese", "common"), ("Pingus", "legendary"), ("Bombay", "common"), ("Beta Cat", "special")]:
        inventory.record(1, name, tier)
    assert [cat.name for cat in inventory.collection(1)] == ["Beta Cat", "Pingus", "Bombay", "Siamese"]
    assert inventory.collection(1)[1] == FoundCat("Pingus", "legendary", 1)


def test_find_and_has(inventory):
    inventory.record(1, "Pingus", "legendary")
    found = inventory.find(1, "Pingus")
    assert found.tier == "legendary" and found.count == 1
    assert found.first_found.tzinfo is not None
    assert inventory.has(1, "Pingus")
    assert not inventory.has(1, "Slungus")
    assert inventory.find(1, "Slungus") is None


def test_users_separate(inventory):
    inventory.record(1, "Pingus", "legendary")
    assert inventory.collection(2) == []
    assert not inventory.has(2, "Pingus")


def test_opens_old_database(tmp_path):
    path = tmp_path / "cat_data" / "cats.db"
    path.parent.mkdir()
    old = sqlite3.connect(path)
    old.execute("""
        CREATE TABLE IF NOT EXISTS found_cats (
        user_id      INTEGER NOT NULL,
        cat_name     TEXT    NOT NULL,
        tier         TEXT    NOT NULL,
        count        INTEGER NOT NULL DEFAULT 1,
        first_found TEXT    NOT NULL,
        PRIMARY KEY (user_id, cat_name)
        )
    """)
    old.execute("INSERT INTO found_cats VALUES (1, 'Bombay', 'common', 3, '2026-12-16T06:49:16.994735+00:00')")
    old.commit()
    old.close()

    inventory = Inventory(path)
    found = inventory.find(1, "Bombay")
    assert found.count == 3
    assert found.first_found == datetime(2026, 12, 16, 6, 49, 16, 994735, tzinfo=timezone.utc)
    assert inventory.record(1, "Bombay", "common") == 4
    inventory.close()


def test_creates_missing_folder(tmp_path):
    inventory = Inventory(tmp_path / "new" / "cats.db")
    assert inventory.record(1, "Bombay", "common") == 1
    inventory.close()


def set_first_found(inventory, user_id, cat_name, when):
    with inventory._db:
        inventory._db.execute("UPDATE found_cats SET first_found = ? WHERE user_id = ? AND cat_name = ?",
                              (when, user_id, cat_name))


def test_leaderboard_ranking(inventory):
    from tetrisbot.cats.inventory import LeaderboardEntry
    # Alice and Bob both have 3 different cats; Bob got there first, but Alice has a legendary. Carol has 2 but caught 9.
    for name, tier in [("Bombay", "common"), ("Siamese", "common"), ("Pingus", "legendary")]:
        inventory.record(1, name, tier)
    for name, tier in [("Bombay", "common"), ("Sonion", "uncommon"), ("Slungus", "epic")]:
        inventory.record(2, name, tier)
    for _ in range(8):
        inventory.record(3, "Bombay", "common")
    inventory.record(3, "Siamese", "common")
    inventory.record(4, "Beta Cat", "special")  # Dave only has a gifted special cat
    for name in ["Bombay", "Siamese", "Pingus"]:
        set_first_found(inventory, 1, name, "2026-12-15T10:00:00+00:00")  # Alice reached 3 on Dec 15
    for name in ["Bombay", "Sonion", "Slungus"]:
        set_first_found(inventory, 2, name, "2026-12-14T10:00:00+00:00")  # Bob reached 3 on Dec 14
    assert inventory.leaderboard() == [
        LeaderboardEntry(user_id=1, different=3, custom=1, caught=3, legendary=1),
        LeaderboardEntry(user_id=2, different=3, custom=2, caught=3, epic=1, uncommon=1),
        LeaderboardEntry(user_id=3, different=2, custom=0, caught=9),
        LeaderboardEntry(user_id=4, different=1, custom=1, caught=0),
    ]


def test_leaderboard_counts_special_cats_as_famous(inventory):
    from tetrisbot.cats.inventory import LeaderboardEntry
    inventory.record(1, "Bombay", "common")
    inventory.record(1, "Beta Cat", "special")
    # A special cat is one more different cat and one more famous cat, but wasn't a /catfact use
    assert inventory.leaderboard() == [LeaderboardEntry(user_id=1, different=2, custom=1, caught=1)]


@pytest.mark.parametrize("winner, loser", [
    (["legendary", "common", "common"], ["epic", "epic", "epic"]),
    (["epic", "common", "common"], ["rare", "rare", "rare"]),
    (["rare", "common", "common"], ["uncommon", "uncommon", "uncommon"]),
    (["uncommon", "common", "common"], ["common", "common", "common"]),
    (["legendary", "epic", "common"], ["legendary", "rare", "rare"]),  # same legendaries: epics decide
])
def test_leaderboard_rarer_cats_win_tie(inventory, winner, loser):
    # The loser got there first, so only rarity can put the winner ahead
    for user_id, tiers, when in [(1, loser, "2026-12-01"), (2, winner, "2026-12-10")]:
        for n, tier in enumerate(tiers):
            inventory.record(user_id, f"Cat {n}", tier)
            set_first_found(inventory, user_id, f"Cat {n}", f"{when}T00:00:00+00:00")
    assert [entry.user_id for entry in inventory.leaderboard()] == [2, 1]


def test_leaderboard_leaves_out_the_bot(inventory):
    from tetrisbot.config import TETRISBOT_USER_ID
    inventory.record(1, "Bombay", "common")
    for name, tier in [("Bombay", "common"), ("Pingus", "legendary")]:
        inventory.record(TETRISBOT_USER_ID, name, tier)
    inventory.give_points(TETRISBOT_USER_ID, -5)
    assert [entry.user_id for entry in inventory.leaderboard()] == [1]
    assert inventory.rank(1) == 1
    assert inventory.points_leaderboard() == [(TETRISBOT_USER_ID, -5)]  # but it's on this one


def test_leaderboard_special_cats_do_not_break_ties(inventory):
    inventory.record(1, "Beta Cat", "special")
    set_first_found(inventory, 1, "Beta Cat", "2026-12-02T00:00:00+00:00")
    inventory.record(2, "Bombay", "common")
    set_first_found(inventory, 2, "Bombay", "2026-12-01T00:00:00+00:00")
    assert [entry.user_id for entry in inventory.leaderboard()] == [2, 1]


def test_leaderboard_more_cats_beat_rarer_cats(inventory):
    for name, tier in [("Bombay", "common"), ("Siamese", "common"), ("Slungus", "epic")]:
        inventory.record(1, name, tier)
    inventory.record(2, "Pingus", "legendary")
    assert [entry.user_id for entry in inventory.leaderboard()] == [1, 2]


def test_leaderboard_more_cats_win_when_equally_rare(inventory):
    inventory.record(1, "Pingus", "legendary")  # first to get there, but with fewer cats
    for name, tier in [("Pingus", "legendary"), ("Bombay", "common")]:
        inventory.record(2, name, tier)
    assert [entry.user_id for entry in inventory.leaderboard()] == [2, 1]


def test_leaderboard_repeats_do_not_break_ties(inventory):
    for user_id in (1, 2):
        inventory.record(user_id, "Pingus", "legendary")
        set_first_found(inventory, user_id, "Pingus", f"2026-12-0{3 - user_id}T00:00:00+00:00")
    for _ in range(5):
        inventory.record(1, "Pingus", "legendary")
    assert [entry.user_id for entry in inventory.leaderboard()] == [2, 1]


def test_leaderboard_first_to_finish_wins_tie(inventory):
    # Both have every cat (here: the same 2). Alice caught far more, but Bob completed his collection first.
    for user_id in (1, 2):
        inventory.record(user_id, "Pingus", "legendary")
        inventory.record(user_id, "Bombay", "common")
    for _ in range(20):
        inventory.record(1, "Bombay", "common")
    set_first_found(inventory, 1, "Pingus", "2026-12-01T00:00:00+00:00")
    set_first_found(inventory, 1, "Bombay", "2026-12-10T00:00:00+00:00")  # Alice finished Dec 10
    set_first_found(inventory, 2, "Pingus", "2026-12-05T00:00:00+00:00")  # Bob finished Dec 5
    set_first_found(inventory, 2, "Bombay", "2026-12-02T00:00:00+00:00")
    assert [entry.user_id for entry in inventory.leaderboard()] == [2, 1]
    # A special cat puts Alice ahead: she now has more different cats
    inventory.record(1, "Beta Cat", "special")
    assert [entry.user_id for entry in inventory.leaderboard()] == [1, 2]


def test_leaderboard_empty(inventory):
    assert inventory.leaderboard() == []


def test_rank(inventory):
    assert inventory.rank(1) is None
    inventory.record(1, "Bombay", "common")
    inventory.record(2, "Bombay", "common")
    inventory.record(2, "Sphynx", "common")
    assert (inventory.rank(2), inventory.rank(1)) == (1, 2)


def test_different_count(inventory):
    assert inventory.different_count(1) == 0
    inventory.record(1, "Bombay", "common")
    inventory.record(1, "Bombay", "common")
    inventory.record(1, "Sonion", "uncommon")
    inventory.record(2, "Sphynx", "common")
    assert inventory.different_count(1) == 2
