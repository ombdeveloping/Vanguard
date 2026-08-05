"""
Background tasks that run on a schedule.
- Daily inactivity check: flags members who haven't sent a message in INACTIVITY_DAYS.
- LOA expiry check: removes the LOA role when a member's leave ends.
"""
import logging
from datetime import timezone

import discord
from discord.ext import commands, tasks

import config
import database as db
import utils

logger = logging.getLogger("milbot.tasks")


class TasksCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.daily_inactivity_check.start()
        self.loa_expiry_check.start()

    def cog_unload(self):
        self.daily_inactivity_check.cancel()
        self.loa_expiry_check.cancel()

    @tasks.loop(hours=24)
    async def daily_inactivity_check(self):
        for guild in self.bot.guilds:
            try:
                await self._check_inactivity(guild)
            except Exception:
                logger.exception("Inactivity check failed for guild %s", guild.id)

    async def _check_inactivity(self, guild: discord.Guild) -> None:
        inactive_records = await db.get_inactive_members(guild.id, config.INACTIVITY_DAYS)
        inactive_role = guild.get_role(config.INACTIVE_ROLE_ID)
        log_channel = self.bot.get_channel(config.INACTIVITY_LOG_CHANNEL_ID)

        for record in inactive_records:
            member = guild.get_member(record["user_id"])
            if not member:
                continue
            if inactive_role and inactive_role not in member.roles:
                await member.add_roles(inactive_role, reason="Automated inactivity check")
                await db.update_member_field(member.id, "is_inactive", True)
                logger.info("Marked %s as inactive in guild %s", member, guild.id)

            if log_channel:
                last = discord.utils.format_dt(record["last_message_at"], "R") if record["last_message_at"] else "Never"
                embed = discord.Embed(
                    title="Inactivity Alert",
                    description=f"{member.mention} ({record['rank_name']}) has been inactive for over {config.INACTIVITY_DAYS} days.",
                    color=config.EMBED_COLOUR_WARNING,
                    timestamp=discord.utils.utcnow(),
                )
                embed.add_field(name="Last Message", value=last, inline=True)
                embed.add_field(name="Branch", value=record["branch"].title(), inline=True)
                embed.set_footer(text=config.EMBED_FOOTER)
                try:
                    await log_channel.send(embed=embed)
                except discord.HTTPException as exc:
                    logger.warning("Could not post inactivity alert: %s", exc)

    @tasks.loop(hours=1)
    async def loa_expiry_check(self):
        """Check for LOAs that have passed their end date and remove the LOA role."""
        for guild in self.bot.guilds:
            try:
                await self._check_loa_expiry(guild)
            except Exception:
                logger.exception("LOA expiry check failed for guild %s", guild.id)

    async def _check_loa_expiry(self, guild: discord.Guild) -> None:
        async with db.pool().acquire() as conn:
            expired = await conn.fetch(
                """
                SELECT * FROM loas
                WHERE ended_early = FALSE
                  AND end_date <= NOW()
                  AND id IN (
                      SELECT MAX(id) FROM loas WHERE ended_early = FALSE GROUP BY user_id
                  )
                """
            )
        loa_role = guild.get_role(config.LOA_ROLE_ID)
        for loa in expired:
            member = guild.get_member(loa["user_id"])
            if not member:
                continue
            if loa_role and loa_role in member.roles:
                await member.remove_roles(loa_role, reason="LOA expired")
            await db.end_loa(loa["id"], early=False)
            await db.update_member_field(loa["user_id"], "is_on_loa", False)
            await utils.send_dm(member, discord.Embed(
                title="LOA Expired",
                description="Your Leave of Absence has ended. You are expected to return to duty.",
                color=config.EMBED_COLOUR_PRIMARY,
            ))

    @tasks.loop(minutes=10)
    async def activity_tracker(self):
        """Placeholder - actual activity is tracked by the on_message event."""
        pass

    @daily_inactivity_check.before_loop
    @loa_expiry_check.before_loop
    async def before_loops(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(TasksCog(bot))
