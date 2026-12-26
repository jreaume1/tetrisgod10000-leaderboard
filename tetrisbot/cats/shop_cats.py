"""Reads shop_cats.json, the cats that can only be bought in /catshop.

A mistake in the file never stops the bot: the broken cat (or the whole file, if it can't be read) is
left out of the shop, and the problem is logged at startup and shown by --check.
"""
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

MAX_NAME_LENGTH = 100  # Discord's limit for a menu option

# What "category" can be in the file -> what /catshop calls it. "Famous meme", since players already know the cats
# from /catfact as "famous cats"
CATEGORIES: dict[str, str] = {
    "video game": "🎮 Video game cats",
    "exploding":  "💥 Exploding cats",
    "famous":     "⭐ Famous meme cats",
    "silly":      "🤪 Silly cats",
    "dog":        "🐶 Dogs",
}

REQUIRED: dict[str, tuple[type, str]] = {
    "name": (str, "text"),
    "title": (str, "text"),
    "photo": (str, "text"),
    "category": (str, "text"),
    "price": (int, "a whole number"),
    "facts": (list, "a list of texts"),
}
OPTIONAL: dict[str, tuple[type, str]] = {"uses_needed": (int, "a whole number"), "cats_needed": (int, "a whole number")}


def entry_problem(entry: Any, taken: set[str]) -> str | None:
    """What's wrong with one cat in the file, or None if it's fine. `taken` is every name already used, in lowercase."""
    if not isinstance(entry, dict):
        return "isn't a { } entry"
    if missing := [key for key in REQUIRED if key not in entry]:
        return f"is missing {', '.join(missing)}"
    fields = REQUIRED | OPTIONAL
    if unknown := [key for key in entry if key not in fields]:
        return f"has something the shop doesn't know: {', '.join(unknown)}"
    for key, value in entry.items():
        kind, description = fields[key]
        if not isinstance(value, kind) or isinstance(value, bool):
            return f"needs {key} to be {description}"
        if kind is str and not value.strip():
            return f"has an empty {key}"
    if len(entry["name"]) > MAX_NAME_LENGTH:
        return f"has a name longer than {MAX_NAME_LENGTH} characters"
    if entry["name"].lower() in taken:
        return "has the same name as another cat"
    if " " in entry["photo"]:
        return "has a space in its photo's file name, which Discord doesn't show properly"
    if entry["category"] not in CATEGORIES:
        return f"has a category that isn't one of: {', '.join(CATEGORIES)}"
    if entry["price"] <= 0 or entry.get("uses_needed", 0) < 0 or entry.get("cats_needed", 0) < 0:
        return "needs a price above 0 and can't need fewer than 0 uses or cats"
    if not entry["facts"] or not all(isinstance(fact, str) and fact.strip() for fact in entry["facts"]):
        return "needs at least one fact, and every fact has to be text"
    return None


def load_shop_cats(path: Path, taken_names: Iterable[str] = ()) -> tuple[list[dict[str, Any]], list[str]]:
    """Read the shop's cats. Returns the good ones (cheapest first, with tier "shop") and a list of problems."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], [f"{path.name} doesn't exist, so the shop is empty"]
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        return [], [f"{path.name} can't be read, so the shop is empty: {err}"]
    entries = data.get("cats") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return [], [f'{path.name} needs a "cats" list, so the shop is empty']

    taken = {name.lower() for name in taken_names}
    cats, problems = [], []
    for number, entry in enumerate(entries, start=1):
        if problem := entry_problem(entry, taken):
            name = entry.get("name") if isinstance(entry, dict) else None
            problems.append(f"{path.name}: cat {number}{f' ({name})' if name else ''} {problem}, so it isn't sold")
            continue
        taken.add(entry["name"].lower())
        cats.append({**entry, "tier": "shop"})
    cats.sort(key=lambda cat: (cat["price"], cat["name"].lower()))
    return cats, problems
