"""
Information and records: history, profile, audit, inactive, recommend.
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

import config
import database as db
import embeds
import utils
from ranks import get_rank_by_role_id

logger = logging.getLogger("milbot.records")

BRANCH_CHOICES = [
    app_commands.Choice(name="Army", value="army"),
    app_commands.Choice(name="Air Force", value="airforce"),
]


class RecordsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="history", description="View a member's personnel action history.")
    @app_commands.describe(member="The member")
    async def history(self, interaction: discord.Interaction, member: discord.Member):
        await interaction.response.defer(ephemeral=True)
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        actions = await db.get_member_history(member.id, limit=15)
        if not actions:
            await interaction.followup.send(embed=embeds.info("No History", "No actions recorded for this member."), ephemeral=True)
            return
        embed = embeds.info(f"Personnel History - {member.display_name}")
        embed.set_thumbnail(url=member.display_avatar.url)
        for action in actions:
            ts = discord.utils.format_dt(action["created_at"], "R")
            value = f"By <@{action['moderator_id']}> {ts}"
            if action["reason"]:
                value += f"\nReason: {action['reason']}"
            if action["old_rank_name"] and action["new_rank_name"]:
                value += f"\n{action['old_rank_name']} -> {action['new_rank_name']}"
            embed.add_field(name=f"#{action['id']} - {action['action_type'].title()}", value=value, inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="profile", description="View a member's full personnel profile.")
    @app_commands.describe(member="The member (defaults to yourself)")
    async def profile(self, interaction: discord.Interaction, member: discord.Member | None = None):
        await interaction.response.defer(ephemeral=True)
        target = member or interaction.user
        record = await db.get_member(target.id)
        if not record:
            await interaction.followup.send(embed=embeds.warning("Not Found", "This member is not in the personnel database."), ephemeral=True)
            return
        awards = await db.get_member_awards(target.id)
        notes = await db.get_member_notes(target.id)
        history = await db.get_member_history(target.id, limit=1)
        embed = embeds.profile(target, dict(record), awards, notes, history)
        if notes and utils.is_at_least(interaction.user, "junior"):
            embed.add_field(name=f"Staff Notes ({len(notes)})", value="\n".join(f"- {n['content']}" for n in notes[:3]), inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="audit", description="Display moderation statistics for the last 24 hours.")
    async def audit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        stats = await db.get_daily_stats(interaction.guild.id)
        embed = embeds.audit_report(stats)
        await interaction.followup.send(embed=embed, ephemeral=True)
        await utils.post_to_channel(self.bot, config.AUDIT_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="inactive", description="List members flagged as inactive and apply inactive role.")
    async def inactive(self, interaction: discord.Interaction):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can run inactivity checks."), ephemeral=True)
            return
        inactive_records = await db.get_inactive_members(interaction.guild.id, config.INACTIVITY_DAYS)
        inactive_role = interaction.guild.get_role(config.INACTIVE_ROLE_ID)
        tagged = []
        for record in inactive_records:
            member = interaction.guild.get_member(record["user_id"])
            if not member:
                continue
            if inactive_role and inactive_role not in member.roles:
                await member.add_roles(inactive_role, reason="Inactivity check")
                await db.update_member_field(member.id, "is_inactive", True)
            last = discord.utils.format_dt(record["last_message_at"], "R") if record["last_message_at"] else "Never"
            tagged.append(f"{member.mention} ({record['rank_name']}) - Last active: {last}")

        if not tagged:
            await interaction.followup.send(embed=embeds.success("Inactivity Check", "No inactive members found."))
            return

        embed = embeds.warning(f"Inactive Members ({len(tagged)})", "\n".join(tagged[:20]))
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.INACTIVITY_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="recommend", description="Recommend a member for promotion.")
    @app_commands.describe(member="The member", suggested_rank="The rank you are recommending", reason="Reason for recommendation")
    async def recommend(self, interaction: discord.Interaction, member: discord.Member, suggested_rank: str, reason: str):
        await interaction.response.defer(ephemeral=True)
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        current_rank = record["rank_name"] if record else "Unknown"
        await db.create_recommendation(member.id, interaction.guild.id, interaction.user.id, current_rank, suggested_rank, reason)
        embed = embeds.recommendation(member, interaction.user, current_rank, suggested_rank, reason)
        await utils.post_to_channel(self.bot, config.RECOMMEND_CHANNEL_ID, embed)
        await interaction.followup.send(embed=embeds.success("Recommendation Submitted", f"Your recommendation for {member.mention} has been posted."), ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(RecordsCog(bot))
