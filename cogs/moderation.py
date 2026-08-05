"""
Moderation commands: warn, unwarn, strike, unstrike, suspend, reinstate, note, inspect.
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

logger = logging.getLogger("milbot.moderation")


class ModerationCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="warn", description="Issue a formal warning to a member.")
    @app_commands.describe(member="The member to warn", reason="Reason for the warning")
    async def warn(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.followup.send(embed=embeds.error("Invalid Target", "You cannot warn yourself."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record:
            await interaction.followup.send(embed=embeds.error("Not Found", "Member not in database."), ephemeral=True)
            return
        new_count = record["warning_count"] + 1
        await db.update_member_field(member.id, "warning_count", new_count)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "warn", reason, metadata={"warning_count": new_count})
        embed = embeds.moderation_action("warn", member, interaction.user, reason, [("Warning Count", str(new_count), True)])
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.warning("Warning Issued", f"You have received a formal warning.\nReason: {reason}\nTotal warnings: {new_count}"))

    @app_commands.command(name="unwarn", description="Remove a warning from a member.")
    @app_commands.describe(member="The member", reason="Reason for removal")
    async def unwarn(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can remove warnings."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record or record["warning_count"] == 0:
            await interaction.followup.send(embed=embeds.warning("No Warnings", "This member has no warnings to remove."), ephemeral=True)
            return
        new_count = record["warning_count"] - 1
        await db.update_member_field(member.id, "warning_count", new_count)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "unwarn", reason, metadata={"warning_count": new_count})
        embed = embeds.moderation_action("unwarn", member, interaction.user, reason, [("Remaining Warnings", str(new_count), True)])
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="strike", description="Issue a formal strike to a member.")
    @app_commands.describe(member="The member", reason="Reason for the strike")
    async def strike(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can issue strikes."), ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.followup.send(embed=embeds.error("Invalid Target", "You cannot strike yourself."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record:
            await interaction.followup.send(embed=embeds.error("Not Found", "Member not in database."), ephemeral=True)
            return
        new_count = record["strike_count"] + 1
        await db.update_member_field(member.id, "strike_count", new_count)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "strike", reason, metadata={"strike_count": new_count})
        embed = embeds.moderation_action("strike", member, interaction.user, reason, [("Strike Count", str(new_count), True)])
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.error("Strike Issued", f"You have received a formal strike.\nReason: {reason}\nTotal strikes: {new_count}"))

        if new_count >= config.STRIKE_AUTO_SUSPEND_COUNT:
            suspended_role = interaction.guild.get_role(config.SUSPENDED_ROLE_ID)
            if suspended_role and suspended_role not in member.roles:
                await member.add_roles(suspended_role, reason=f"Auto-suspend: {new_count} strikes")
                await db.update_member_field(member.id, "is_suspended", True)
                await db.log_action(interaction.guild.id, member.id, self.bot.user.id, "suspend", f"Auto-suspended after {new_count} strikes")
                auto_embed = embeds.moderation_action("suspend", member, interaction.guild.me, f"Auto-suspended after reaching {new_count} strikes.")
                await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, auto_embed)
                await utils.send_dm(member, embeds.error("Auto-Suspended", f"You have been automatically suspended after receiving {new_count} strikes."))

    @app_commands.command(name="unstrike", description="Remove a strike from a member.")
    @app_commands.describe(member="The member", reason="Reason for removal")
    async def unstrike(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can remove strikes."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record or record["strike_count"] == 0:
            await interaction.followup.send(embed=embeds.warning("No Strikes", "This member has no strikes to remove."), ephemeral=True)
            return
        new_count = record["strike_count"] - 1
        await db.update_member_field(member.id, "strike_count", new_count)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "unstrike", reason, metadata={"strike_count": new_count})
        embed = embeds.moderation_action("unstrike", member, interaction.user, reason, [("Remaining Strikes", str(new_count), True)])
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="suspend", description="Place a member on suspension.")
    @app_commands.describe(member="The member", reason="Reason for suspension")
    async def suspend(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can suspend members."), ephemeral=True)
            return
        suspended_role = interaction.guild.get_role(config.SUSPENDED_ROLE_ID)
        if not suspended_role:
            await interaction.followup.send(embed=embeds.error("Configuration Error", "Suspended role not found."), ephemeral=True)
            return
        if suspended_role in member.roles:
            await interaction.followup.send(embed=embeds.warning("Already Suspended", "This member is already suspended."), ephemeral=True)
            return
        await member.add_roles(suspended_role, reason=f"Suspended by {interaction.user}: {reason}")
        await db.update_member_field(member.id, "is_suspended", True)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "suspend", reason)
        embed = embeds.moderation_action("suspend", member, interaction.user, reason)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.error("Suspended", f"You have been suspended.\nReason: {reason}"))

    @app_commands.command(name="reinstate", description="Lift a member's suspension.")
    @app_commands.describe(member="The member", reason="Reason for reinstatement")
    async def reinstate(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can reinstate members."), ephemeral=True)
            return
        suspended_role = interaction.guild.get_role(config.SUSPENDED_ROLE_ID)
        if not suspended_role or suspended_role not in member.roles:
            await interaction.followup.send(embed=embeds.warning("Not Suspended", "This member is not suspended."), ephemeral=True)
            return
        await member.remove_roles(suspended_role, reason=f"Reinstated by {interaction.user}: {reason}")
        await db.update_member_field(member.id, "is_suspended", False)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "reinstate", reason)
        embed = embeds.moderation_action("reinstate", member, interaction.user, reason)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.success("Reinstated", f"Your suspension has been lifted.\nReason: {reason}"))

    @app_commands.command(name="note", description="Add an internal staff note to a member's record.")
    @app_commands.describe(member="The member", content="The note content")
    async def note(self, interaction: discord.Interaction, member: discord.Member, content: str):
        await interaction.response.defer(ephemeral=True)
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        await db.add_note(member.id, interaction.guild.id, interaction.user.id, content)
        await interaction.followup.send(embed=embeds.success("Note Added", f"Note added to {member.mention}'s record."), ephemeral=True)

    @app_commands.command(name="inspection", description="Check a member's nickname, rank roles, and status.")
    @app_commands.describe(member="The member to inspect")
    async def inspection(self, interaction: discord.Interaction, member: discord.Member):
        await interaction.response.defer(ephemeral=True)
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record:
            await interaction.followup.send(embed=embeds.warning("Not Found", "Member not in personnel database."), ephemeral=True)
            return

        rank = get_rank_by_role_id(record["rank_role_id"])
        rank_ok = rank is not None and interaction.guild.get_role(record["rank_role_id"]) in member.roles
        expected_nick = f"{rank.abbr} | {record['name']}" if rank else f"? | {record['name']}"
        nick_ok = member.nick == expected_nick
        status_ok = not record["is_suspended"]

        embed = embeds.inspection_result(member, rank_ok, nick_ok, status_ok, expected_nick, member.nick)
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(ModerationCog(bot))
