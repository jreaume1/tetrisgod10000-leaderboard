"""/ily and /undress."""
import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.checks import mentions_for
from tetrisbot.config import TGOD_DISCORD_USER_ID


class Fun(commands.Cog):
    """Silly commands."""

    @app_commands.command(name="ily", description="<3")
    async def ily(self, interaction: discord.Interaction, user: discord.Member | None = None) -> None:
        """Send love to Tetrisgod or a friend. :)

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member | None
            the target user.
        """
        if user is None:
            # Love for Tetrisgod10000, without pinging him
            await interaction.response.send_message(f"I love you <@{TGOD_DISCORD_USER_ID}>!",
                                                    allowed_mentions=discord.AllowedMentions.none())
            return
        await interaction.response.send_message(f"I love you {user.mention}!", allowed_mentions=mentions_for(user))

    @app_commands.command(name="undress", description="The Frongle command. Use at your own risk...")
    async def undress(self, interaction: discord.Interaction, user: discord.Member | None) -> None:
        """The Frongle command.

        Parameters
        -----------
        interaction: discord.Interaction
            the slash command Discord interaction that initiates the function.
        user: discord.Member | None
            the target user.
        """
        target_user = user or interaction.user
        await interaction.response.send_message(f"gET fUCkIN nAKeD {target_user.mention}!!!1!1!!",
                                                allowed_mentions=mentions_for(target_user))
