"""
Administrative commands: LOA, end LOA, award, remove medal, event, ping, help.
"""
import logging
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

import config
import database as db
import embeds
import utils

logger = logging.getLogger("milbot.admin")

BRANCH_CHOICES = [
    app_commands.Choice(name="Army", value="Army"),
    app_commands.Choice(name="Air Force", value="Air Force"),
]


class AdminCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="loa", description="Place a member on Leave of Absence.")
    @app_commands.describe(member="The member", reason="Reason for LOA", end_date="Return date in DD/MM/YYYY format")
    async def loa(self, interaction: discord.Interaction, member: discord.Member, reason: str, end_date: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return

        parsed_end = utils.parse_date(end_date)
        if not parsed_end:
            await interaction.followup.send(embed=embeds.error("Invalid Date", "Use DD/MM/YYYY format."), ephemeral=True)
            return

        now = discord.utils.utcnow()
        if parsed_end <= now:
            await interaction.followup.send(embed=embeds.error("Invalid Date", "End date must be in the future."), ephemeral=True)
            return

        duration_days = (parsed_end - now).days
        review_flagged = duration_days > config.LOA_REVIEW_DAYS

        loa_role = interaction.guild.get_role(config.LOA_ROLE_ID)
        if loa_role and loa_role not in member.roles:
            await member.add_roles(loa_role, reason=f"LOA by {interaction.user}")

        await db.create_loa(member.id, interaction.guild.id, reason, parsed_end, review_flagged)
        await db.update_member_field(member.id, "is_on_loa", True)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "loa", reason, metadata={"end_date": end_date, "duration_days": duration_days, "review_flagged": review_flagged})

        embed = embeds.loa_notice(member, parsed_end, reason, review_flagged)
        embed.add_field(name="Approved by", value=interaction.user.mention, inline=True)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.LOA_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.info("Leave of Absence", f"Your LOA has been approved.\nReturn date: {discord.utils.format_dt(parsed_end, 'D')}\nReason: {reason}"))

    @app_commands.command(name="endloa", description="End a member's Leave of Absence.")
    @app_commands.describe(member="The member")
    async def endloa(self, interaction: discord.Interaction, member: discord.Member):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return

        active_loa = await db.get_active_loa(member.id)
        if not active_loa:
            await interaction.followup.send(embed=embeds.warning("No Active LOA", "This member does not have an active LOA."), ephemeral=True)
            return

        loa_role = interaction.guild.get_role(config.LOA_ROLE_ID)
        if loa_role and loa_role in member.roles:
            await member.remove_roles(loa_role, reason=f"LOA ended by {interaction.user}")

        early = discord.utils.utcnow() < active_loa["end_date"]
        await db.end_loa(active_loa["id"], early=early)
        await db.update_member_field(member.id, "is_on_loa", False)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "endloa", "LOA ended", metadata={"early": early})

        embed = embeds.success("LOA Ended", f"{member.mention}'s LOA has been ended{' early' if early else ''}.")
        embed.add_field(name="Ended by", value=interaction.user.mention, inline=True)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.LOA_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.success("LOA Ended", "Your Leave of Absence has ended. You are now expected to be active again."))

    @app_commands.command(name="award", description="Award a medal or ribbon to a member.")
    @app_commands.describe(member="The member", award_role="The award role", reason="Reason for the award")
    async def award(self, interaction: discord.Interaction, member: discord.Member, award_role: discord.Role, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can issue awards."), ephemeral=True)
            return
        if award_role in member.roles:
            await interaction.followup.send(embed=embeds.warning("Already Awarded", f"{member.mention} already has {award_role.mention}."), ephemeral=True)
            return

        await member.add_roles(award_role, reason=f"Award by {interaction.user}: {reason}")
        await db.add_award(member.id, interaction.guild.id, award_role.id, award_role.name, interaction.user.id, reason)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "award", reason, metadata={"award_role_id": award_role.id, "award_name": award_role.name})

        embed = embeds.success("Award Granted", f"{member.mention} has been awarded **{award_role.name}**.")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(name="Awarded by", value=interaction.user.mention, inline=True)
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.AWARD_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.success("Award Received", f"You have been awarded **{award_role.name}**.\nReason: {reason}"))

    @app_commands.command(name="removemedal", description="Remove an award or medal from a member.")
    @app_commands.describe(member="The member", award_role="The award role to remove", reason="Reason")
    async def removemedal(self, interaction: discord.Interaction, member: discord.Member, award_role: discord.Role, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can remove awards."), ephemeral=True)
            return
        if award_role not in member.roles:
            await interaction.followup.send(embed=embeds.warning("Not Found", f"{member.mention} does not have {award_role.mention}."), ephemeral=True)
            return
        await member.remove_roles(award_role, reason=f"Award removed by {interaction.user}: {reason}")
        await db.remove_award(member.id, award_role.id)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "removemedal", reason, metadata={"award_role_id": award_role.id, "award_name": award_role.name})
        embed = embeds.warning("Award Removed", f"{award_role.name} has been removed from {member.mention}.")
        embed.add_field(name="Reason", value=reason, inline=False)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.AWARD_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="event", description="Post a branch event announcement.")
    @app_commands.describe(branch="Army or Air Force", event_name="Name of the event", description="Full event details")
    @app_commands.choices(branch=BRANCH_CHOICES)
    async def event(self, interaction: discord.Interaction, branch: app_commands.Choice[str], event_name: str, description: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        embed = embeds.event_embed(branch.value, event_name, description, interaction.user)
        await utils.post_to_channel(self.bot, config.EVENT_CHANNEL_ID, embed)
        await interaction.followup.send(embed=embeds.success("Event Posted", f"Event posted to the event channel."), ephemeral=True)

    @app_commands.command(name="ping", description="Check the bot's latency.")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            embed=embeds.info("Latency", f"Websocket latency: **{round(self.bot.latency * 1000)}ms**"),
            ephemeral=True,
        )

    @app_commands.command(name="help", description="Display available commands and their permissions.")
    async def help(self, interaction: discord.Interaction):
        tier = utils.get_staff_tier(interaction.user)
        embed = embeds.info("Command Reference")
        embed.add_field(name="All Members", value="`/autorole` `/verify` `/profile` `/ping` `/help`", inline=False)
        if tier >= 1:
            embed.add_field(name="Junior Staff", value="`/promote` `/warn` `/note` `/inspection` `/history` `/recommend` `/loa` `/endloa` `/assign` `/event` `/audit`", inline=False)
        if tier >= 2:
            embed.add_field(name="Admin", value="`/demote` `/masspromote` `/massdemote` `/fire` `/discharge` `/transfer` `/unwarn` `/strike` `/unstrike` `/suspend` `/reinstate` `/award` `/removemedal` `/inactive` `/restore`", inline=False)
        if tier >= 3:
            embed.add_field(name="Owner", value="All commands. No rank restriction on targets.", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(AdminCog(bot))
