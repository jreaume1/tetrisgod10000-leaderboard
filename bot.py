import os
from dotenv import load_dotenv
from discord.ext import commands
import discord
import httpx
import random
from pathlib import Path
from typing import Any, TypedDict

# Load/set environment variables
load_dotenv()
DISCORD_BOT_TOKEN: str = os.environ["DISCORD_BOT_TOKEN"]
CAT_API_KEY: str = os.environ["CAT_API_KEY"]
CAT_IMAGE_URL: str = "https://api.thecatapi.com/v1/images/search"

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

TIERS: dict[str, tuple[str, discord.Color]] = {
    "common":    ("⚪ COMMON",       discord.Color.light_grey()),
    "uncommon":  ("🟢 UNCOMMON",     discord.Color.green()),
    "rare":      ("🔵 RARE",         discord.Color.blue()),
    "epic":      ("🟣 EPIC",         discord.Color.purple()),
    "legendary": ("✨ LEGENDARY ✨", discord.Color.gold()),
}


class RareCat(TypedDict):
    name: str
    tier: str
    title: str
    photo: str
    chance: float
    facts: list[str]


RARE_CATS: list[RareCat] = [
    {
        "name": "Pingus",
        "tier": "legendary",
        "title": "Your cat: Pingus",
        "photo": "pingus.jpg",
        "chance": 1 / 250,
        "facts": [
            "Pingus was originally a culdesac cat that Tetrisgod would let chill in his house.",
            "No one knows how he gets up there, but Pingus loves to patrol the rooftop.",
            "Pingus is a brown mackerel tabby, the rarest breed of all: Pingus.",
        ],
    },
    {
        "name": "Slungus",
        "tier": "epic",
        "title": "Your cat: ...wait, that's Slungus",
        "photo": "slungus.jpg",
        "chance": 1 / 150,
        "facts": [
            "follow @fatgoopyload on instagram",
        ],
    },
    {
        "name": "Mr. Penis",
        "tier": "epic",
        "title": "Your cat: Mr. Penis",
        "photo": "mrpeniscat.jpg",
        "chance": 1 / 125,
        "facts": [
            "👀",
        ],
    },
    {
        "name": "Pibble",
        "tier": "epic",
        "title": "Your cat: ...wait, that's Pibble",
        "photo": "pibble.jpg",
        "chance": 1 / 100,
        "facts": [
            "I am Pibble. Wash mah bellay! Clean mah bellay! Rub mah bellay!",
        ],
    },
    {
        "name": "Money Spread Cat",
        "tier": "rare",
        "title": "Your cat: Money Spread Cat",
        "photo": "money_spread_critter_cat.jpg",
        "chance": 1 / 50,
        "facts": [
            "This cute critter cat loves flexing on all of his haters. He pays his owner's rent with cuddles and annoying her.",
        ],
    },
    {
        "name": "Sonion",
        "tier": "uncommon",
        "title": "Your cat: Sonion",
        "photo": "sonion.jpg",
        "chance": 1 / 25,
        "facts": [
            "This is Sonion AKA Vimy. He is a very handsome and good boy.",
        ],
    },
]

# Set Discord bot description and intents (permissions)
bot_description = """
Tetrisgod10000 PopFlash stat bot.
"""
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix=commands.when_mentioned,
                   description=bot_description, intents=intents)


BOT_CHANNELS: set[str] = {"bot", "bot-test"}


def in_bot_channel(interaction: discord.Interaction) -> bool:
    """Returns True if the command was used in one of the bot's designated text channels."""
    return (isinstance(interaction.channel, discord.TextChannel)
            and interaction.channel.name in BOT_CHANNELS)


@bot.event
async def on_ready() -> None:
    """
    Called when the client is done preparing the data received from Discord.
    """
    # Tell the type checker that User is filled up at this point
    assert bot.user is not None

    # Load all of the bot's commands on startup so they are ready to use
    await bot.tree.sync()

    # Print bot startup logs
    print(f'Logged in as {bot.user} (ID: {bot.user.id})')
    print('------')


# Stats command
# TODO: Add a parameter that allow's the calling user to pull stats from a set range of time (from [date] to [date], last played game, last [num] games, etc.)
@bot.tree.command(name="getstats", description="Fetches a user's stats and outputs them in the bot channel.")
async def get_stats(interaction: discord.Interaction, stat: str | None = None, user: discord.Member | None = None) -> None:
    """Fetches a specific user's stats and outputs them in the bot channel.

    Parameters
    -----------
    interaction: discord.Interaction
        the slash command Discord interaction that initiates the function.
    stat: str | None
        the type of statistic to fetch from the PopFlash API (i.e. matches, kills, assists, deaths, etc.). If not set, the bot will output lifetime stats for all categories.
    user: discord.Member | None
        the Discord user calling the command to request their PopFlash stats. If not set, the bot will output the specified stats for the user calling the command.
    """
    if isinstance(interaction.channel, discord.TextChannel) and interaction.channel.name == "bot-test":
        target_user = user or interaction.user  # the user whose stats to fetch
        # the label of the type of stat to fetch
        stat_label = stat if stat else "overall"

        await (interaction.response.send_message(f"{target_user.display_name}\'s {stat_label} stats: ", ephemeral=True))
    else:
        await interaction.response.send_message("Please use this command in the #bot text channel.", ephemeral=True)


# Poop command
@bot.tree.command(name="undress", description="The Frongle command. Use at your own risk...")
async def get_stats(interaction: discord.Interaction, user: discord.Member | None) -> None:
    """The Frongle command.

    Parameters
    -----------
    interaction: discord.Interaction
        the slash command Discord interaction that initiates the function.
    user: discord.Member | None
        the target user.
    """
    if not in_bot_channel(interaction):
        await interaction.response.send_message(
            "Please use this command in the #bot text channel.", ephemeral=True)
        return

    target_user = user or interaction.user  # the user the command will mention
    await interaction.response.send_message(f"gET fUCkIN nAKeD {target_user.mention}!!!1!1!!")


# Cat fact command
def roll_rare_cat() -> RareCat | None:
    """Return a rare cat if this /catfact hits one of their chances, otherwise None."""
    roll: float = random.random()
    for cat in RARE_CATS:
        if roll < cat["chance"]:
            return cat
        roll -= cat["chance"]
    return None


def rare_cat_message(cat: RareCat) -> tuple[discord.Embed, discord.File]:
    """Build the embed and attached photo for a rare cat."""
    image = discord.File(ASSETS_DIR / cat["photo"], filename=cat["photo"])
    label, color = TIERS[cat["tier"]]
    description = f"**{cat['title']}**"
    embed = discord.Embed(
        title=description, description=label, color=color)
    embed.set_image(url=f"attachment://{cat['photo']}")
    embed.add_field(name="Cat fun fact:", value=random.choice(
        cat["facts"]), inline=False)
    return embed, image


async def get_cat() -> tuple[str, str, str]:
    """Returns a random cat image, its breed name, and a fact about that breed from TheCatAPI."""
    async with httpx.AsyncClient(timeout=10, headers={"x-api-key": CAT_API_KEY}) as client:
        # Send a GET request to only receive images that have breed information attached
        response: httpx.Response = await client.get(CAT_IMAGE_URL, params={"has_breeds": 1})
        response.raise_for_status()  # check for errors based on response status

        # Get a random cat breed name, image, and fun fact
        cat_info: dict[str, Any] = response.json()[0]
        cat_image: str = cat_info["url"]
        cat_breed: dict[str, Any] = cat_info["breeds"][0]
        cat_breed_name: str = cat_breed["name"]
        cat_breed_description: str | None = cat_breed.get("description")
        cat_breed_history: str | None = cat_breed.get("history")
        cat_fact_list: list[str] = [text for text in (
            cat_breed_description, cat_breed_history) if text]
        # Select a random fun fact from the cat fact list
        cat_fact: str = random.choice(cat_fact_list)

    # Return a tuple containing the cat information
    return (cat_image, cat_breed_name, cat_fact)


@bot.tree.command(name="catfact", description="Sends a message with a random cat breed in the bot channel. :D")
async def get_stats(interaction: discord.Interaction) -> None:
    """Sends a message with a random cat breed in the bot channel.

    Parameters
    -----------
    interaction: discord.Interaction
        the slash command Discord interaction that initiates the function.
    """
    if not in_bot_channel(interaction):
        await interaction.response.send_message(
            "Please use this command in the #bot text channel.", ephemeral=True)
        return

    # Defer the interaction until the response from the cat API is received
    await interaction.response.defer()

    # Check to see if the user rolled a rare cat
    rare_cat = roll_rare_cat()
    if rare_cat:
        embed, image = rare_cat_message(rare_cat)
        await interaction.followup.send(embed=embed, file=image)
        return

    # Attempt to fetch the cat information TheCatAPI
    try:
        cat_image_url, cat_breed_name, cat_fact = await get_cat()
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as err:
        await interaction.followup.send(f"Sorry, I wasn't able to fetch a cat: {err} :(")
        return

    # Upon successful API response, create and send the Discord message containing the embedded content
    label, color = TIERS["common"]
    description = f"**Your cat: {cat_breed_name}**"
    cat_message = discord.Embed(
        title=description, description=label, color=color)
    cat_message.set_image(url=cat_image_url)
    cat_message.add_field(name="Cat fun fact:",
                          value=cat_fact, inline=False)
    await interaction.followup.send(embed=cat_message)


# Start the Discord bot
bot.run(DISCORD_BOT_TOKEN)
