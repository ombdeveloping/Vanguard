"""
Entry point. Loads config and ranks, connects the database, registers cogs,
syncs slash commands, and starts the bot.
"""
import asyncio
import logging

import discord
from discord.ext import commands

import config
import database as db
from ranks import load_ranks

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("milbot")

COGS = [
    "cogs.personnel",
    "cogs.moderation",
    "cogs.records",
    "cogs.admin",
    "cogs.tasks",
]


class MilBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        try:
            await db.connect()
        except Exception as exc:
            logger.error("Database connection failed: %s", exc)
            raise

        for cog in COGS:
            try:
                await self.load_extension(cog)
                logger.info("Loaded cog: %s", cog)
            except Exception as exc:
                logger.error("Failed to load cog %s: %s", cog, exc)
                raise

        guild = discord.Object(id=config.GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        logger.info("Slash commands synced to guild %s.", config.GUILD_ID)

    async def on_ready(self):
        logger.info("Logged in as %s (%s)", self.user, self.user.id)

    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        await db.update_activity(message.author.id, message.guild.id)

    async def on_guild_remove(self, guild: discord.Guild):
        logger.warning("Removed from guild %s (%s).", guild.name, guild.id)

    async def close(self):
        await db.close()
        await super().close()


def main():
    load_ranks()
    bot = MilBot()
    bot.run(config.BOT_TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
