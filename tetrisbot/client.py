"""The bot itself: loads the command groups, syncs them with Discord and replies to command errors."""
import asyncio
import logging
import signal
import sys

import discord
from discord import app_commands
from discord.ext import commands

from tetrisbot.cats.catalog import CUSTOM_CATS, SHOP_PROBLEMS
from tetrisbot.cats.catapi import CatAPI
from tetrisbot.cats.inventory import Inventory
from tetrisbot.cats.rolls import missing_photos
from tetrisbot.checks import mods_only
from tetrisbot.commands.auction import Auctions
from tetrisbot.commands.cats import Cats
from tetrisbot.commands.fun import Fun
from tetrisbot.commands.shop import Shop
from tetrisbot.commands.stats import Stats
from tetrisbot.commands.trade import Trades
from tetrisbot.commands.tradeup import TradeUps
from tetrisbot.commands.undopurchase import UndoPurchases
from tetrisbot.commands.undosale import UndoSales
from tetrisbot.config import ASSETS_DIR, INVENTORY_DB_PATH, TETRISBOT_USER_ID, TIP_CHANNEL, Secrets
from tetrisbot.logchannel import ALERT, ChannelLogHandler

log = logging.getLogger(__name__)

# Commands only the GIVE_CAT_ROLES can use, and what to tell everyone else they can't do
MOD_COMMANDS = {"givecat": "give away cats", "givecatpoints": "give away cat points", "undosale": "undo sales",
                "undopurchase": "undo purchases"}

# Discord shows its own "This command is outdated" message without telling the bot, so this goes up when it can happen
OUTDATED_TIP = ("🔄 **The bot was just updated!** If Discord says a command is outdated, press **Ctrl + R** on a computer, "
                "or fully close and reopen the app on your phone.")

# Signals that stop the bot; SIGHUP doesn't exist on Windows
STOP_SIGNALS = tuple(getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name))
# Most seconds to spend posting the last log lines when shutting down, so a slow Discord can't hang it
FINAL_FLUSH_TIMEOUT = 10.0


def describe_option(value: object) -> str:
    """How a slash command option appears in the log: people by display name and ID, the rest as typed."""
    if isinstance(value, (discord.Member, discord.User)):
        return f"{value.display_name} ({value.id})"
    return str(value)  # a person Discord didn't send details for is a discord.Object, shown with its ID


class TetrisBot(commands.Bot):
    """Tetrisbot10000."""

    def __init__(self, secrets: Secrets, *, inventory: Inventory | None = None, cat_api: CatAPI | None = None,
                 log_handler: ChannelLogHandler | None = None) -> None:
        # Slash commands don't need the privileged message content intent
        super().__init__(command_prefix=commands.when_mentioned, description="Tetrisgod10000 PopFlash stat bot.",
                         intents=discord.Intents.default())
        self.inventory = inventory if inventory is not None else Inventory(INVENTORY_DB_PATH)
        self.cat_api = cat_api if cat_api is not None else CatAPI(secrets.cat_api_key)
        self.tree.error(self.on_app_command_error)
        # Posts the log to #bot-logs; None in tests and --check
        self.log_handler = log_handler
        self._log_task: asyncio.Task | None = None
        self._times_ready = 0
        self._changed_commands: list[str] = []  # the ones this update changed or removed
        self._shutting_down = False
        self._close_task: asyncio.Task | None = None

    def handle_stop_signals(self) -> None:
        """Shut down cleanly on Ctrl-C (SIGINT), SIGTERM (systemd, Docker, `kill`) or SIGHUP (terminal closed).

        Without this, a second Ctrl-C during shutdown makes asyncio abort it before the 🛑 alert is
        posted, and `uv run` passes Ctrl-C on to the bot on top of the one the terminal sends.
        """
        loop = asyncio.get_running_loop()
        for stop_signal in STOP_SIGNALS:
            try:
                loop.add_signal_handler(stop_signal, self.on_stop_signal, stop_signal)
            except (NotImplementedError, RuntimeError, ValueError):  # Windows, or not the main thread
                pass

    def on_stop_signal(self, stop_signal: signal.Signals) -> None:
        # Already shutting down: let it finish and post the alert. `uv run` and the terminal
        # both send Ctrl-C, and a second close() would cut the first one's final post short.
        if self._shutting_down or self._close_task is not None:
            return
        log.info("Got %s, shutting down", stop_signal.name)
        self._close_task = asyncio.create_task(self.close())

    async def add_command_groups(self) -> None:
        """Add every slash command to the bot."""
        await self.add_cog(Stats())
        await self.add_cog(Fun())
        await self.add_cog(Cats(self.inventory, self.cat_api))
        await self.add_cog(TradeUps(self.inventory))
        await self.add_cog(Shop(self.inventory))
        await self.add_cog(Trades(self.inventory))
        await self.add_cog(Auctions(self, self.inventory))
        await self.add_cog(UndoSales(self.inventory))
        await self.add_cog(UndoPurchases(self.inventory))

    async def setup_hook(self) -> None:
        """Runs once after logging in: add the commands and make them available in Discord."""
        log.warning("🔄 Tetrisbot10000 is starting up", extra=ALERT)
        self.handle_stop_signals()
        if self.log_handler is not None:
            self._log_task = asyncio.create_task(self.log_handler.run(self))
        for cat in missing_photos(CUSTOM_CATS, ASSETS_DIR):
            log.warning("%s has no photo at assets/%s; %s", cat["name"], cat["photo"],
                        "nobody can buy it in /catshop" if cat["tier"] == "shop"
                        else "/catfact will show a normal cat instead if it's rolled")
        for problem in SHOP_PROBLEMS:
            log.error(problem)  # an error, so it pings the developers
        await self.add_command_groups()
        try:
            before = await self.command_versions()
            await self.tree.sync()
            now = await self.command_versions()
            self._changed_commands = [name for name, version in before.items() if now.get(name) != version]
        except discord.HTTPException:
            # Keep running: Discord still has the commands from the last successful sync
            log.exception("Couldn't sync slash commands with Discord")
        await self.give_itself_every_cat()

    async def command_versions(self) -> dict[str, str]:
        """The slash commands Discord has, with their versions. Discord only gives a command a new one when it changes."""
        return {command["name"]: command["version"] for command in await self.http.get_global_commands(self.application_id)}

    async def post_refresh_tip(self) -> None:
        """Tell players how to refresh Discord, because it calls the commands that changed outdated until they do."""
        for channel in self.get_all_channels():
            if not isinstance(channel, discord.TextChannel) or channel.name != TIP_CHANNEL:
                continue
            try:
                async for message in channel.history(limit=200):
                    if message.author == self.user and message.content == OUTDATED_TIP:
                        await message.delete()  # the last update's, so there's only ever one
                await channel.send(OUTDATED_TIP)
            except discord.HTTPException:
                log.warning("Couldn't post the tip about refreshing Discord", exc_info=True)

    async def give_itself_every_cat(self) -> None:
        """Give the bot's own account every cat it doesn't have yet: famous, special, shop and every breed.

        Runs at every start, so it also gets newly added cats. It isn't ranked on /catleaderboard.
        """
        breeds = await self.cat_api.catchable_breeds()
        if breeds is None:
            log.warning("Couldn't get the breed list, so the bot gets any new breeds the next time it starts")
        cats = dict.fromkeys(sorted(breeds or ()), "common") | {cat["name"]: cat["tier"] for cat in CUSTOM_CATS}
        if given := self.inventory.give_missing(TETRISBOT_USER_ID, cats):
            log.info("Gave the bot %s cat%s it didn't have", len(given), "s" if len(given) != 1 else "")

    async def on_ready(self) -> None:
        """Once connected, log who the bot is logged in as and alert that it's up; alert again on a new session."""
        assert self.user is not None
        self._times_ready += 1
        if self._times_ready == 1:
            log.info("Logged in as %s (ID: %s)", self.user, self.user.id)
            log.warning("✅ Tetrisbot10000 is connected and ready", extra=ALERT)
            if self._changed_commands:
                log.info("This update changed /%s", ", /".join(self._changed_commands))
                await self.post_refresh_tip()
        else:
            log.warning("🔌 Tetrisbot10000 reconnected to Discord with a new session", extra=ALERT)

    async def on_app_command_completion(self, interaction: discord.Interaction,
                                        command: app_commands.Command | app_commands.ContextMenu) -> None:
        """Log every slash command someone uses."""
        where = f"#{interaction.channel}" if interaction.channel else "a DM"
        options = " ".join(f"{name}:{describe_option(value)}" for name, value in interaction.namespace)
        # display_name: their nickname in this server if they set one, else their Discord display name
        log.info("%s (%s) used /%s%s in %s", interaction.user.display_name, interaction.user.id, command.qualified_name,
                 f" {options}" if options else "", where)

    async def on_app_command_error(self, interaction: discord.Interaction,
                                   error: app_commands.AppCommandError) -> None:
        """Reply when a command is on cooldown or someone can't use a mod command; log every other error."""
        if isinstance(error, app_commands.CommandOnCooldown):
            seconds = max(1, round(error.retry_after))
            await interaction.response.send_message(
                f"⏳ Slow down! You can use /{interaction.command.name} again in "
                f"{seconds} second{'s' if seconds != 1 else ''}.", ephemeral=True)
            return
        if isinstance(error, app_commands.CheckFailure) and interaction.command and interaction.command.name in MOD_COMMANDS:
            await interaction.response.send_message(mods_only(MOD_COMMANDS[interaction.command.name]), ephemeral=True)
            return
        await app_commands.CommandTree.on_error(self.tree, interaction, error)

    async def close(self) -> None:
        """Post the last log lines, disconnect, then close TheCatAPI connection and the database."""
        if self._shutting_down:
            return await super().close()
        self._shutting_down = True
        log.warning("🛑 Tetrisbot10000 is shutting down", extra=ALERT)
        if self._log_task is not None:
            self._log_task.cancel()
            try:
                await asyncio.wait_for(self.log_handler.flush_to(self), FINAL_FLUSH_TIMEOUT)
            except TimeoutError:
                print("Timed out posting the last log lines to Discord", file=sys.stderr)
        await super().close()
        await self.cat_api.aclose()
        self.inventory.close()
