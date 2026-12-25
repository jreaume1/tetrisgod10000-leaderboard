"""Tests for the one-off scripts' message parsing."""
from types import SimpleNamespace as NS

import discord

from scripts.backfill_cats import parse_catch
from scripts.give_beta_cat import BETA_CAT, is_catfact_reply


def reply(title, image=None, attachments=(), user_id=5, author=9, interaction=True):
    embed = discord.Embed(title=title, description="⚪ COMMON")
    if image:
        embed.set_image(url=image)
    return NS(author=NS(id=author), embeds=[embed], attachments=[NS(filename=a) for a in attachments],
              interaction_metadata=NS(user=NS(id=user_id, name="alice")) if interaction else None)


def test_give_beta_cat_finds_catfact_replies():
    assert BETA_CAT["name"] == "Beta Cat"
    assert is_catfact_reply(reply("**Your cat: Bombay**"), bot_id=9)
    assert not is_catfact_reply(reply("I love you"), bot_id=9)
    assert not is_catfact_reply(reply("**Your cat: Bombay**", author=1), bot_id=9)
    assert not is_catfact_reply(reply("**Your cat: Bombay**", interaction=False), bot_id=9)


def test_backfill_parses_custom_and_breed_cats():
    sonion = reply("**Your cat: Sonion**", "attachment://sonion.jpg", ["sonion.jpg"])
    assert parse_catch(sonion) == (5, "Sonion", "uncommon")
    bombay = reply("**Your cat: Bombay**", "https://cdn2.thecatapi.com/images/x.jpg")
    assert parse_catch(bombay) == (5, "Bombay", "common")
    assert parse_catch(reply("Your cat:", "https://cdn2.thecatapi.com/images/y.jpg")) is None
    assert parse_catch(reply("**Your cat: Beta Cat!**", "attachment://beta_cat.gif", ["beta_cat.gif"])) is None
