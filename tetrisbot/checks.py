"""Who can use what, and who may be pinged."""
import discord

from tetrisbot.config import BOT_CHANNELS, GIVE_CAT_ROLE_IDS, GIVE_CAT_ROLES, NO_PING_ROLE_IDS, TGOD_DISCORD_USER_ID

WRONG_CHANNEL = "Please use this command in the #cat-fact text channel."


def in_bot_channel(interaction: discord.Interaction) -> bool:
    """True if the command was used in one of the bot's cat channels."""
    return isinstance(interaction.channel, discord.TextChannel) and interaction.channel.name in BOT_CHANNELS


def can_ping(user: discord.abc.User) -> bool:
    """False for Tetrisgod and anyone with a no-ping role."""
    if user.id == TGOD_DISCORD_USER_ID:
        return False
    return not any(role.id in NO_PING_ROLE_IDS for role in getattr(user, "roles", []))


def mentions_for(user: discord.abc.User) -> discord.AllowedMentions:
    """Allow pinging only this user, and only if they can be pinged."""
    return discord.AllowedMentions(users=[user]) if can_ping(user) else discord.AllowedMentions.none()


def can_give_cats(interaction: discord.Interaction) -> bool:
    """True for server admins and members with one of the GIVE_CAT_ROLES."""
    member = interaction.user
    if not isinstance(member, discord.Member):
        return False
    return member.guild_permissions.administrator or any(role.id in GIVE_CAT_ROLE_IDS for role in member.roles)


def mods_only(action: str) -> str:
    """What to tell someone without one of the GIVE_CAT_ROLES, e.g. mods_only("give away cats")."""
    *others, last = GIVE_CAT_ROLES
    return f"🚫 Only the {', '.join(others)} and {last} roles can {action}."
