"""The custom cats, their rarity tiers and odds.

To add a custom cat, add an entry to CUSTOM_CATS and put its picture in assets/.
Cats with tier "special" are never rolled by /catfact; admins give them out with /givecat, and some are given
automatically the first time someone does something.
Cats sold in /catshop go in shop_cats.json instead.
"""
from typing import NotRequired, TypedDict

import discord

from tetrisbot.cats.shop_cats import load_shop_cats
from tetrisbot.config import SHOP_CATS_PATH

TIERS: dict[str, tuple[str, discord.Color]] = {
    "common":    ("⚪ COMMON",       discord.Color.light_grey()),
    "uncommon":  ("🟢 UNCOMMON",     discord.Color.green()),
    "rare":      ("🔵 RARE",         discord.Color.blue()),
    "epic":      ("🟣 EPIC",         discord.Color.purple()),
    "legendary": ("✨ LEGENDARY ✨", discord.Color.gold()),
    "shop":      ("🛒 SHOP CAT 🛒",  discord.Color.teal()),
    "special":   ("💫 SPECIAL 💫",   discord.Color.magenta()),
}

# Order of tiers in /catinventory, rarest first
TIER_ORDER: list[str] = ["special", "shop", "legendary",
                         "epic", "rare", "uncommon", "common"]

# Odds of a /catfact landing in each tier, a little better than CS2 case odds (Restricted 15.98%, Classified 3.2%,
# Covert 0.64%, Rare Special Item 0.26%). Everything else (78.5%) is a common breed.
# A tier's odds are shared between its cats by their "weight", so adding a cat to a tier
# makes the other cats in that tier a bit rarer, but never changes the tier's odds.
TIER_CHANCE: dict[str, float] = {
    "legendary": 0.003,
    "epic":      0.007,
    "rare":      0.035,
    "uncommon":  0.17,
}

# How many times someone has to have used /catfact before they can get a tier. Until then, rolling it gives a normal cat
TIER_USES_NEEDED: dict[str, int] = {"legendary": 50}


# What players see custom cats called ("Famous cats found: 3/11"). The code keeps calling them custom cats.
CUSTOM_CAT_PLAYER_NAME = "famous"


class CustomCat(TypedDict):
    """A cat with its own picture, as opposed to a random breed from TheCatAPI."""
    name: str
    tier: str
    title: str
    photo: str  # file name in assets/
    # optional: who took the photo and its licence, shown with the picture (also listed in assets/CREDITS.md)
    credit: NotRequired[str]
    # optional: this cat's share of its tier's TIER_CHANCE compared to the others (default 1)
    weight: NotRequired[float]
    # optional, special cats only: footer shown when /givecat gives this cat
    gift_footer: NotRequired[str]
    # optional, special cats only: how anyone can get it. /catalog lists it even for people without it;
    # leave it out for limited edition cats, which only show for people who have them
    how_to_get: NotRequired[str]
    # optional: /catalog shows "???" instead of the name until the user finds it
    hidden: NotRequired[bool]
    # shop cats only: its category in /catshop (see CATEGORIES in shop_cats.py), the price in points, and how many times someone must have used /catfact to buy it (default 0)
    category: NotRequired[str]
    price: NotRequired[int]
    uses_needed: NotRequired[int]
    cats_needed: NotRequired[int]
    facts: list[str]


CUSTOM_CATS: list[CustomCat] = [
    # Special cats: /catfact never rolls these. Admins give them out with /givecat
    {
        "name": "Beta Cat",
        "tier": "special",
        "title": "Your cat: Beta Cat!",
        "photo": "beta_cat.gif",
        "gift_footer": "Thank you for beta testing! 💖",
        "facts": [
            "Only the bot's beta testers have this cat. Thank you for helping!",
        ],
    },
    {
        # Given automatically by /catfact on Christmas Day 2026 (see christmas.py)
        "name": "Christmas Pingus",
        "tier": "special",
        "title": "Your cat: Christmas Pingus!",
        "photo": "christmas_pingus.png",
        "gift_footer": "Merry Christmas! 🎄",
        "facts": [
            "Christmas Pingus is a gift for everyone who used /catfact on Christmas Day 2026.",
        ],
    },
    {
        # Given for someone's first auction, whether they start it or bid on it (see commands/gifts.py)
        "name": "Auction Cat",
        "tier": "special",
        "title": "Your cat: Auction Cat!",
        "photo": "auction_cat.jpg",
        "credit": "Anne Worner, CC BY-NC-SA 2.0",
        "gift_footer": "For your first auction!",
        "how_to_get": "start an auction with /catauction, or bid on one",
        "facts": [
            "Auction Cat only raised its paw to wave. It now owns a boat.",
        ],
    },
    {
        # Given for someone's first /sellcats sale (see commands/gifts.py)
        "name": "Seller Cat",
        "tier": "special",
        "title": "Your cat: Seller Cat!",
        "photo": "seller_cat.jpg",
        "credit": "Takashi Hososhima, CC BY-SA 2.0",
        "gift_footer": "For your first sale!",
        "how_to_get": "sell a cat with /sellcats",
        "facts": [
            "Seller Cat runs the register. All sales are final, and so are all naps.",
        ],
    },
    {
        # Given for someone's first /catshop cat (see commands/gifts.py)
        "name": "Marketplace Cat",
        "tier": "special",
        "title": "Your cat: Marketplace Cat!",
        "photo": "marketplace_cat.jpg",
        "credit": "Fuzzy Gerdes, CC BY 2.0",
        "gift_footer": "For buying your first shop cat!",
        "how_to_get": "buy a cat from /catshop",
        "facts": [
            "Marketplace Cat is a real shop cat named Quincy, from a store in Austin, Texas.",
        ],
    },
    {
        # Given to both players for their first /cattrade (see commands/gifts.py)
        "name": "Trader Cat",
        "tier": "special",
        "title": "Your cat: Trader Cat!",
        "photo": "trader_cat.jpg",
        "credit": "frankieleon, CC BY 2.0",
        "gift_footer": "For your first trade!",
        "how_to_get": "trade with someone using /cattrade",
        "facts": [
            "Trader Cat is sitting on the money. Trader Cat will not be taking questions.",
        ],
    },
    {
        "name": "Pingus",
        "tier": "legendary",
        "title": "Your cat: OMG! It's Pingus!!!",
        "photo": "pingus.jpg",
        "weight": 0.5,
        "facts": [
            "Pingus was originally a culdesac cat that Tetrisgod would let chill in his house.",
            "No one knows how he gets up there, but Pingus loves to patrol the rooftop.",
            "Pingus is a brown mackerel tabby, the rarest cat of all.",
        ],
    },
    {
        "name": "Snow Leopard Mei Mei",
        "tier": "legendary",
        "title": "Your cat: Mei Mei!",
        "photo": "mei_mei.jpg",
        "facts": [
            "*paws at you*\nMei Mei is a fierce mountain predator... mostly.",
        ],
    },
    {
        "name": "Slungus",
        "tier": "epic",
        "hidden": True,
        "title": "Your cat: ...wait, that's Slungus!",
        "photo": "slungus.jpg",
        "weight": 0.5,  # hidden cats are the hardest in their tier
        "facts": [
            "follow @fatgoopyload on instagram",
        ],
    },
    {
        "name": "Mr. Penis",
        "tier": "epic",
        "title": "Your cat: Mr. Penis",
        "photo": "mrpeniscat.jpg",
        "facts": [
            "👀",
        ],
    },
    {
        "name": "Pibble",
        "tier": "epic",
        "title": "Your cat: ...wait, that's Pibble!",
        "photo": "pibble.jpg",
        "facts": [
            "I am Pibble. Wash mah bellay! Clean mah bellay! Rub mah bellay!",
        ],
    },
    {
        "name": "Gill Davis",
        "tier": "epic",
        "title": "Gill Davis",
        "photo": "gill_davis.png",
        "facts": [
            "my name is gil davis and i bought a house.",
        ],
    },
    {
        "name": "EVUL FROG",
        "tier": "rare",
        "hidden": True,
        "title": "Your cat: Oh shit... That's an evil frog!",
        "photo": "evul_frog.jpg",
        "weight": 0.5,
        "facts": [
            "Don't let this frog fool you. It is a very evil fucked up and twisted bellay slapper.",
        ],
    },
    {
        "name": "Shrimp",
        "tier": "rare",
        "title": "Your cat: Shrimp Cat",
        "photo": "shrimp_cat.jpg",
        "facts": [
            "Shrimp was found at 6 months old after a long night drinking. "
            "His favorite food is shrimp kibble and he has a dot on his nose.",
        ],
    },
    {
        "name": "Turkuś Cat",
        "tier": "rare",
        "title": "Your cat: Turkuś Cat",
        "photo": "turkus_cat.jpg",
        "facts": [
            "🗿🗿🗿"
        ],
    },
    {
        "name": "Galaxy cat with sunglasses",
        "tier": "rare",
        "title": "Your cat: Galaxy cat with sunglasses",
        "photo": "epic_cat.jpg",
        "facts": [
            "Le epic trendy cat.",
        ],
    },
    {
        "name": "Chicken Pingus",
        "tier": "rare",
        "title": "Your cat: Chicken Pingus",
        "photo": "pingus_chicken.jpg",
        "facts": [
            "Tetrisgod10000's trusty CS2 companion and sidekick. Welcomed into the world on 9/28/26.",
        ],
    },
    {
        "name": "Money Spread Cat",
        "tier": "rare",
        "title": "Your cat: Money Spread Cat",
        "photo": "money_spread_critter_cat.jpg",
        "facts": [
            "This cute critter cat loves flexing on all of his haters. He pays his owner rent with cuddles and annoying her.",
        ],
    },
    {
        "name": "Sonion",
        "tier": "uncommon",
        "title": "Your cat: Sonion",
        "photo": "sonion.jpg",
        "facts": [
            "This is Sonion AKA King Vimy. He is a very handsome and good boy.",
        ],
    },
    {
        "name": "Ajra",
        "tier": "uncommon",
        "title": "Your cat: Ajra",
        "photo": "ajra.jpg",
        "facts": [
            "This is grunt's dog Ajra. She is a chill Russian spaniel who loves belly rubs and butt pats."
        ]
    },
    {
        "name": "Oliver",
        "tier": "uncommon",
        "title": "Your cat: Oliver",
        "photo": "ollie.jpg",
        "facts": [
            "In 2016 Ollie attempted to save Harambe from being killed. He threw his body in front of Harambe like the secret service, but he is so smol that unfortunately it didn’t work. \\:(",
        ],
    },
    {
        "name": "Łajka",
        "tier": "uncommon",
        "title": "Your cat: Łajka",
        "photo": "Łajka.jpg",
        "facts": [
                "Łajka loves to get in Turkuś cat's personal space. She has visited 10 different countries and has even shidded right in front of Latvia's biggest cathedral—call that a holy shit."
        ],
    },
    {
        "name": "Mr. Baby",
        "tier": "uncommon",
        "title": "Your cat: Mr. Baby",
        "photo": "Mr.Baby.jpg",
        "facts": [
            "Mr. Baby is Slipper's cat. He is just a cute wittle baby."
        ],
    },
    {
        "name": "Scrooge",
        "tier": "uncommon",
        "title": "Your cat: Scrooge",
        "photo": "scrooge.png",
        "facts": [
            "Scrooge is a neighborhood cat that Terp's main chick feeds. He is called Scrooge because he is one greedy mf and would steal the food and treats given to other neighborhood cats. Scrooge loves staying fed so much that he will not let you pet him unless you give him food."
        ],
    },
    {
        "name": "Tabasco",
        "tier": "uncommon",
        "title": "Your cat: Tabasco",
        "photo": "tabasco.jpg",
        "facts": [
            "Tabasco is one of kitty's cats. She is a sister to Poblano. Tabasco loves her chicken bucket toy and her belly rubs."
        ],
    },
    {
        "name": "Poblano",
        "tier": "uncommon",
        "title": "Your cat: Poblano",
        "photo": "poblano.jpg",
        "facts": [
            "Poblano is one of kitty's cats. She is a sister to Tabasco. Pobby loves her egg toy and her butt pats."
        ],
    },
    {
        "name": "Monty",
        "tier": "uncommon",
        "title": "Your cat: Monty",
        "photo": "monty.jpg",
        "facts": [
            "Monty is a 3-year-old merle French Bulldog. Make sure you never leave your beer unwatched because Monty has a drinking problem and he WILL find it."
        ],
    },
]

# Cats only sold in /catshop, cheapest first, and anything wrong in their file
SHOP_CATS, SHOP_PROBLEMS = load_shop_cats(SHOP_CATS_PATH, [cat["name"] for cat in CUSTOM_CATS])
CUSTOM_CATS += SHOP_CATS

CUSTOM_CAT_BY_NAME: dict[str, CustomCat] = {
    cat["name"]: cat for cat in CUSTOM_CATS}


def cat_weight(name: str) -> float:
    """A cat's "weight" in its tier. Below 1 means it's rarer than the others there; breeds are all 1."""
    cat = CUSTOM_CAT_BY_NAME.get(name)
    return cat.get("weight", 1.0) if cat else 1.0


# Cats that can only be given: with /givecat, or automatically
SPECIAL_CATS: dict[str, CustomCat] = {
    cat["name"]: cat for cat in CUSTOM_CATS if cat["tier"] == "special"}
