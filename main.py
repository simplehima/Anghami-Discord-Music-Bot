import logging
import logging.handlers

import discord
from discord.ext import commands

from config import ADMINS, ONLY_ADMINS, PREFIX, TOKEN
from help_cog import help_cog
from music_ang import music_ang

logger = logging.getLogger('discord')
logger.setLevel(logging.INFO)

handler = logging.handlers.RotatingFileHandler(
    filename='discord.log',
    encoding='utf-8',
    maxBytes=32 * 1024 * 1024,
    backupCount=5,
)
handler.setFormatter(logging.Formatter(
    '[{asctime}] [{levelname}] {name}: {message}', '%Y-%m-%d %H:%M:%S', style='{'))
logger.addHandler(handler)

intents = discord.Intents.default()
intents.message_content = True  # needed for $prefix commands (enable in dev portal)
intents.voice_states = True


class AnghamiBot(commands.Bot):
    async def setup_hook(self):
        # runs once, unlike on_ready which fires on every reconnect
        params = {"logger": logger, "admins": ADMINS, "only_admins": ONLY_ADMINS}
        await self.add_cog(help_cog(self, **params))
        await self.add_cog(music_ang(self, **params))
        synced = await self.tree.sync()
        logger.info("Synced %d slash command(s)", len(synced))

    async def on_ready(self):
        logger.info("Logged in as %s", self.user)
        print(f"Logged in as {self.user}")


bot = AnghamiBot(command_prefix=PREFIX, intents=intents, help_command=None)

if __name__ == '__main__':
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN missing. Put it in .env")
    bot.run(TOKEN, log_handler=None)
