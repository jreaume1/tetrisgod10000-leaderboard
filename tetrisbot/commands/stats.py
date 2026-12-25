"""/getstats (PopFlash stats)."""
import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.config import STATS_CHANNEL


class Stats(commands.Cog):
    """PopFlash stats."""

    # TODO: Add a parameter that allows the calling user to pull stats from a set range of time
    # (from [date] to [date], last played game, last [num] games, etc.)
    @app_commands.command(name="getstats", description="Fetches a user's stats and outputs them in the bot channel.")
    async def get_stats(self, interaction: discord.Interaction, stat: str | None = None,
                        user: discord.Member | None = None) -> None:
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
        if not (isinstance(interaction.channel, discord.TextChannel) and interaction.channel.name == STATS_CHANNEL):
            await interaction.response.send_message(
                f"Please use this command in the #{STATS_CHANNEL} text channel.", ephemeral=True)
            return
        target_user = user or interaction.user
        stat_label = stat or "overall"
        # PopFlash stats aren't wired up yet: this needs a Discord ID -> PopFlash ID mapping
        await interaction.response.send_message(f"{target_user.display_name}'s {stat_label} stats: ", ephemeral=True)
