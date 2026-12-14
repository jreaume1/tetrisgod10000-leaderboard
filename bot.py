import os
from dotenv import load_dotenv
from discord.ext import commands
import discord

# Load/set environment variables
load_dotenv()
DISCORD_BOT_TOKEN = os.environ["DISCORD_BOT_TOKEN"]

# Set Discord bot description and intents (permissions)
bot_description = """
Tetrisgod10000 PopFlash stat bot.
"""
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix=commands.when_mentioned,
                   description=bot_description, intents=intents)


@bot.event
async def on_ready():
    """
    Called when the client is done preparing the data received from Discord.
    """
    # Tell the type checker that User is filled up at this point
    assert bot.user is not None

    # Print bot startup logs
    print(f'Logged in as {bot.user} (ID: {bot.user.id})')
    print('------')

    # Load all of the bot's commands on startup so they are ready to use
    await bot.tree.sync()


# TODO: Add a parameter that allow's the calling user to pull stats from a set range of time (from [date] to [date], last played game, last [num] games, etc.)
@bot.tree.command(name="getstats", description="Fetches a user's stats and outputs them in the bot channel.")
async def get_stats(interaction: discord.Interaction, type: str | None = None, user: discord.Member | None = None) -> None:
    """Fetches a specific user's stats and outputs them in the bot channel

    Parameters
    -----------
    interaction: discord.Interaction
        the slash command Discord interaction that initiates the function.
    type: str | None
        the type of statistic to fetch from the PopFlash API (i.e. matches, kills, assists, deaths, etc.). If not set, the bot will output lifetime stats for all categories.
    user: discord.Member | None
        the Discord user calling the command to request their PopFlash stats. If not set, the bot will get the specified stats for the user calling the command.
    """
    if isinstance(interaction.channel, discord.TextChannle) and interaction.channel.name == "bot-test":
        target_user = user or interaction.user
        stat_label = type if type else "overall"
        await (interaction.response.send_message(f"{user.display_name}\'s {type} stats: "))


@bot.tree.command(name="poop", description="gET fUCkIN nAKeD!!!1!1!!")
async def get_stats(interaction: discord.Interaction, user: discord.Member) -> None:
    """The Frongle command.

    Parameters
    -----------
    interaction: discord.Interaction
        the slash command Discord interaction that initiates the function.
    user: discord.Member
        the Discord user calling the poop command.
    """
    if interaction.channel.name == "bot-test":
        await interaction.response.send_message(f"gET fUCkIN nAKeD {user.mention}!!!1!1!!")
    return None


# Start the Discord bot
bot.run(DISCORD_BOT_TOKEN)
