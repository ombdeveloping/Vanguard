"""
Core personnel management: promote, demote, masspromote, massdemote,
verify, autorole, fire, discharge, transfer, assign, restore.
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

import config
import database as db
import embeds
import utils
from ranks import (
    get_all_ranks,
    get_rank_by_name,
    get_rank_by_role_id,
    is_higher_or_equal,
    rank_names_for_autocomplete,
    all_rank_role_ids,
)

logger = logging.getLogger("milbot.personnel")

BRANCH_CHOICES = [
    app_commands.Choice(name="Army", value="army"),
    app_commands.Choice(name="Air Force", value="airforce"),
]


async def _rank_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    member_option = getattr(interaction.namespace, "member", None)
    branch = "army"
    if member_option:
        record = await db.get_member(member_option.id)
        if record:
            branch = record["branch"]
    names = rank_names_for_autocomplete(branch)
    return [app_commands.Choice(name=n, value=n) for n in names if current.lower() in n.lower()][:25]


class PersonnelCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="autorole", description="Assign the starter crew role.")
    async def autorole(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        role = interaction.guild.get_role(config.CREW_ROLE_ID)
        if not role:
            await interaction.followup.send(embed=embeds.error("Configuration Error", "Crew role not found."), ephemeral=True)
            return
        if role in interaction.user.roles:
            await interaction.followup.send(embed=embeds.warning("Already Assigned", "You already have the crew role."), ephemeral=True)
            return
        await interaction.user.add_roles(role, reason="Autorole")
        await interaction.followup.send(embed=embeds.success("Role Assigned", "You have been given the crew role. Use `/verify` to enlist."), ephemeral=True)

    @app_commands.command(name="verify", description="Enlist into the Army or Air Force.")
    @app_commands.describe(name="Your in-game name", branch="Army or Air Force")
    @app_commands.choices(branch=BRANCH_CHOICES)
    async def verify(self, interaction: discord.Interaction, name: str, branch: app_commands.Choice[str]):
        await interaction.response.defer(ephemeral=True)
        existing = await db.get_member(interaction.user.id)
        if existing:
            await interaction.followup.send(embed=embeds.warning("Already Enlisted", "You are already verified."), ephemeral=True)
            return

        branch_value = branch.value
        ranks = get_all_ranks(branch_value)
        starting_rank = ranks[-1]

        branch_role_id = config.ARMY_MEMBER_ROLE_ID if branch_value == "army" else config.AIRFORCE_MEMBER_ROLE_ID
        branch_role = interaction.guild.get_role(branch_role_id)
        verified_role = interaction.guild.get_role(config.VERIFIED_ROLE_ID)
        rank_role = interaction.guild.get_role(starting_rank.role_id)

        missing = [r for r in (branch_role, verified_role, rank_role) if r is None]
        if missing:
            await interaction.followup.send(embed=embeds.error("Configuration Error", "One or more required roles are missing."), ephemeral=True)
            return

        roles_to_add = [r for r in (branch_role, verified_role, rank_role) if r not in interaction.user.roles]
        if roles_to_add:
            await interaction.user.add_roles(*roles_to_add, reason="Verification")

        try:
            await interaction.user.edit(nick=f"{starting_rank.abbr} | {name}", reason="Verification")
        except discord.Forbidden:
            pass

        await db.upsert_member(interaction.user.id, interaction.guild.id, name, branch_value, starting_rank.role_id, starting_rank.name, starting_rank.abbr)
        await db.log_action(interaction.guild.id, interaction.user.id, interaction.user.id, "verify", f"Enlisted in {branch_value}", new_rank_name=starting_rank.name, new_rank_role_id=starting_rank.role_id)
        await interaction.followup.send(embed=embeds.success("Enlisted", f"Welcome to the {branch_value.title()}, {name}. Starting rank: {starting_rank.name}."), ephemeral=True)

    @app_commands.command(name="promote", description="Promote a member to a new rank.")
    @app_commands.describe(member="The member to promote", name="Their name", rank="The new rank", reason="Reason for promotion")
    @app_commands.autocomplete(rank=_rank_autocomplete)
    async def promote(self, interaction: discord.Interaction, member: discord.Member, name: str, rank: str, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "You do not have permission to promote."), ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.followup.send(embed=embeds.error("Invalid Target", "You cannot promote yourself."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record:
            await interaction.followup.send(embed=embeds.error("Not Found", "Member not in personnel database."), ephemeral=True)
            return
        new_rank = get_rank_by_name(rank, record["branch"])
        if not new_rank:
            await interaction.followup.send(embed=embeds.error("Invalid Rank", f"`{rank}` is not a valid rank."), ephemeral=True)
            return
        old_rank = get_rank_by_role_id(record["rank_role_id"])
        moderator_rank = utils.get_member_rank(interaction.user)
        if not utils.is_at_least(interaction.user, "owner") and moderator_rank:
            if is_higher_or_equal(new_rank, moderator_rank):
                await interaction.followup.send(embed=embeds.error("Permission Denied", "You cannot promote to a rank equal to or above your own."), ephemeral=True)
                return
            if old_rank and is_higher_or_equal(old_rank, moderator_rank):
                await interaction.followup.send(embed=embeds.error("Permission Denied", "You cannot manage members ranked equal to or above you."), ephemeral=True)
                return
        await utils.apply_rank_change(interaction.guild, member, old_rank, new_rank, name)
        await db.upsert_member(member.id, interaction.guild.id, name, record["branch"], new_rank.role_id, new_rank.name, new_rank.abbr)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "promote", reason, old_rank.name if old_rank else None, new_rank.name, old_rank.role_id if old_rank else None, new_rank.role_id)
        embed = embeds.promotion(member, interaction.user, old_rank, new_rank, reason)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.PROMOTION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.success("Promoted", f"You have been promoted to **{new_rank.name}**.\nReason: {reason}"))

    @app_commands.command(name="demote", description="Demote a member to a lower rank.")
    @app_commands.describe(member="The member to demote", name="Their name", rank="The new rank", reason="Reason for demotion")
    @app_commands.autocomplete(rank=_rank_autocomplete)
    async def demote(self, interaction: discord.Interaction, member: discord.Member, name: str, rank: str, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can demote members."), ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.followup.send(embed=embeds.error("Invalid Target", "You cannot demote yourself."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record:
            await interaction.followup.send(embed=embeds.error("Not Found", "Member not in database."), ephemeral=True)
            return
        new_rank = get_rank_by_name(rank, record["branch"])
        if not new_rank:
            await interaction.followup.send(embed=embeds.error("Invalid Rank", f"`{rank}` is not a valid rank."), ephemeral=True)
            return
        old_rank = get_rank_by_role_id(record["rank_role_id"])
        moderator_rank = utils.get_member_rank(interaction.user)
        if not utils.is_at_least(interaction.user, "owner") and moderator_rank and old_rank and is_higher_or_equal(old_rank, moderator_rank):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "You cannot manage members ranked equal to or above you."), ephemeral=True)
            return
        await utils.apply_rank_change(interaction.guild, member, old_rank, new_rank, name)
        await db.upsert_member(member.id, interaction.guild.id, name, record["branch"], new_rank.role_id, new_rank.name, new_rank.abbr)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "demote", reason, old_rank.name if old_rank else None, new_rank.name, old_rank.role_id if old_rank else None, new_rank.role_id)
        embed = embeds.demotion(member, interaction.user, old_rank, new_rank, reason)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.DEMOTION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.warning("Demoted", f"You have been demoted to **{new_rank.name}**.\nReason: {reason}"))

    @app_commands.command(name="masspromote", description="Promote multiple members. Input: user_id:RankName,... (max 10).")
    @app_commands.describe(entries="Comma-separated user_id:RankName pairs", reason="Reason")
    async def masspromote(self, interaction: discord.Interaction, entries: str, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can mass promote."), ephemeral=True)
            return
        results = await _mass_rank_change(interaction, entries, reason, "promote")
        embed = embeds.success("Mass Promotion Complete", "\n".join(results))
        embed.add_field(name="Reason", value=reason, inline=False)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.PROMOTION_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="massdemote", description="Demote multiple members. Input: user_id:RankName,... (max 10).")
    @app_commands.describe(entries="Comma-separated user_id:RankName pairs", reason="Reason")
    async def massdemote(self, interaction: discord.Interaction, entries: str, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can mass demote."), ephemeral=True)
            return
        results = await _mass_rank_change(interaction, entries, reason, "demote")
        embed = embeds.success("Mass Demotion Complete", "\n".join(results))
        embed.add_field(name="Reason", value=reason, inline=False)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.DEMOTION_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="fire", description="Remove military roles and permanently ban a member.")
    @app_commands.describe(member="The member to fire", reason="Reason for termination")
    async def fire(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can fire members."), ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.followup.send(embed=embeds.error("Invalid Target", "You cannot fire yourself."), ephemeral=True)
            return
        if member.id == interaction.guild.owner_id:
            await interaction.followup.send(embed=embeds.error("Invalid Target", "The server owner cannot be fired."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        old_rank = get_rank_by_role_id(record["rank_role_id"]) if record else None
        moderator_rank = utils.get_member_rank(interaction.user)
        if not utils.is_at_least(interaction.user, "owner") and moderator_rank and old_rank and is_higher_or_equal(old_rank, moderator_rank):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "You cannot fire someone ranked equal to or above you."), ephemeral=True)
            return
        await utils.send_dm(member, embeds.error("Terminated", f"You have been fired and banned.\nReason: {reason}"))
        rank_roles = [interaction.guild.get_role(rid) for rid in all_rank_role_ids() if interaction.guild.get_role(rid)]
        if rank_roles:
            await member.remove_roles(*rank_roles, reason="Fired")
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "fire", reason, old_rank.name if old_rank else None)
        await interaction.guild.ban(member, reason=f"Fired by {interaction.user}: {reason}", delete_message_days=0)
        embed = embeds.moderation_action("fire", member, interaction.user, reason)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="discharge", description="Remove military roles without banning.")
    @app_commands.describe(member="The member to discharge", reason="Reason")
    async def discharge(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can discharge members."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        old_rank = get_rank_by_role_id(record["rank_role_id"]) if record else None
        rank_roles = [interaction.guild.get_role(rid) for rid in all_rank_role_ids() if interaction.guild.get_role(rid)]
        if rank_roles:
            await member.remove_roles(*rank_roles, reason="Discharge")
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "discharge", reason, old_rank.name if old_rank else None)
        embed = embeds.moderation_action("discharge", member, interaction.user, reason)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.MODERATION_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.warning("Discharged", f"You have been discharged.\nReason: {reason}"))

    @app_commands.command(name="transfer", description="Transfer a member to another branch.")
    @app_commands.describe(member="The member", branch="Target branch", reason="Reason")
    @app_commands.choices(branch=BRANCH_CHOICES)
    async def transfer(self, interaction: discord.Interaction, member: discord.Member, branch: app_commands.Choice[str], reason: str):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can transfer members."), ephemeral=True)
            return
        record = await db.get_member(member.id)
        if not record:
            await interaction.followup.send(embed=embeds.error("Not Found", "Member not in database."), ephemeral=True)
            return
        if record["branch"] == branch.value:
            await interaction.followup.send(embed=embeds.warning("No Change", f"Member is already in the {branch.name}."), ephemeral=True)
            return
        old_branch_role = interaction.guild.get_role(config.ARMY_MEMBER_ROLE_ID if record["branch"] == "army" else config.AIRFORCE_MEMBER_ROLE_ID)
        new_branch_role = interaction.guild.get_role(config.ARMY_MEMBER_ROLE_ID if branch.value == "army" else config.AIRFORCE_MEMBER_ROLE_ID)
        old_rank = get_rank_by_role_id(record["rank_role_id"])
        if old_branch_role:
            await member.remove_roles(old_branch_role, reason="Branch transfer")
        if old_rank:
            old_role = interaction.guild.get_role(old_rank.role_id)
            if old_role:
                await member.remove_roles(old_role, reason="Branch transfer")
        new_ranks = get_all_ranks(branch.value)
        starting_rank = new_ranks[-1]
        new_rank_role = interaction.guild.get_role(starting_rank.role_id)
        roles_to_add = [r for r in (new_branch_role, new_rank_role) if r]
        if roles_to_add:
            await member.add_roles(*roles_to_add, reason="Branch transfer")
        try:
            await member.edit(nick=f"{starting_rank.abbr} | {record['name']}", reason="Branch transfer")
        except discord.Forbidden:
            pass
        await db.upsert_member(member.id, interaction.guild.id, record["name"], branch.value, starting_rank.role_id, starting_rank.name, starting_rank.abbr)
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "transfer", reason, record["rank_name"], starting_rank.name, record["rank_role_id"], starting_rank.role_id, {"from_branch": record["branch"], "to_branch": branch.value})
        embed = embeds.moderation_action("transfer", member, interaction.user, reason, [("From", record["branch"].title(), True), ("To", branch.name, True), ("New Rank", starting_rank.name, True)])
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.TRANSFER_LOG_CHANNEL_ID, embed)
        await utils.send_dm(member, embeds.info("Branch Transfer", f"Transferred to the **{branch.name}** at rank **{starting_rank.name}**.\nReason: {reason}"))

    @app_commands.command(name="assign", description="Assign a member to a unit role.")
    @app_commands.describe(member="The member", unit_role="The unit role")
    async def assign(self, interaction: discord.Interaction, member: discord.Member, unit_role: discord.Role):
        await interaction.response.defer()
        if not utils.is_at_least(interaction.user, "junior"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Insufficient permissions."), ephemeral=True)
            return
        await member.add_roles(unit_role, reason=f"Assigned by {interaction.user}")
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "assign", f"Assigned to {unit_role.name}", metadata={"role_id": unit_role.id})
        embed = embeds.success("Unit Assignment", f"{member.mention} has been assigned to {unit_role.mention}.")
        embed.add_field(name="Assigned by", value=interaction.user.mention, inline=True)
        await interaction.followup.send(embed=embed)
        await utils.post_to_channel(self.bot, config.TRANSFER_LOG_CHANNEL_ID, embed)

    @app_commands.command(name="restore", description="Restore a previous personnel action.")
    @app_commands.describe(member="The member", action_id="Action ID from /history")
    async def restore(self, interaction: discord.Interaction, member: discord.Member, action_id: int):
        await interaction.response.defer(ephemeral=True)
        if not utils.is_at_least(interaction.user, "admin"):
            await interaction.followup.send(embed=embeds.error("Permission Denied", "Only admins can restore actions."), ephemeral=True)
            return
        action = await db.get_action_by_id(action_id)
        if not action or action["target_id"] != member.id:
            await interaction.followup.send(embed=embeds.error("Not Found", "Action not found for this member."), ephemeral=True)
            return
        restored = []
        record = await db.get_member(member.id)
        if action["action_type"] in ("promote", "demote") and action["old_rank_role_id"]:
            old_rank = get_rank_by_role_id(action["old_rank_role_id"])
            current_rank = get_rank_by_role_id(action["new_rank_role_id"]) if action["new_rank_role_id"] else None
            if old_rank and record:
                await utils.apply_rank_change(interaction.guild, member, current_rank, old_rank, record["name"])
                await db.upsert_member(member.id, interaction.guild.id, record["name"], record["branch"], old_rank.role_id, old_rank.name, old_rank.abbr)
                restored.append(f"Rank reverted to {old_rank.name}")
        if action["action_type"] == "suspend":
            suspended_role = interaction.guild.get_role(config.SUSPENDED_ROLE_ID)
            if suspended_role and suspended_role in member.roles:
                await member.remove_roles(suspended_role, reason="Restore")
                await db.update_member_field(member.id, "is_suspended", False)
                restored.append("Suspension removed")
        if action["action_type"] == "warn" and record and record["warning_count"] > 0:
            await db.update_member_field(member.id, "warning_count", record["warning_count"] - 1)
            restored.append("Warning count decremented")
        if action["action_type"] == "strike" and record and record["strike_count"] > 0:
            await db.update_member_field(member.id, "strike_count", record["strike_count"] - 1)
            restored.append("Strike count decremented")
        await db.log_action(interaction.guild.id, member.id, interaction.user.id, "restore", f"Restored action #{action_id}", metadata={"restored_action_id": action_id})
        embed = embeds.success("Action Restored", "\n".join(restored)) if restored else embeds.warning("Restore", "No restorable changes found for that action type.")
        await interaction.followup.send(embed=embed, ephemeral=True)


async def _mass_rank_change(interaction: discord.Interaction, entries: str, reason: str, action_type: str) -> list[str]:
    pairs = [e.strip() for e in entries.split(",") if e.strip()]
    if len(pairs) > 10:
        return ["Error: Maximum 10 members per operation."]
    results = []
    log_channel = config.PROMOTION_LOG_CHANNEL_ID if action_type == "promote" else config.DEMOTION_LOG_CHANNEL_ID
    for pair in pairs:
        if ":" not in pair:
            results.append(f"Skipped `{pair}` - expected user_id:RankName")
            continue
        uid_str, rank_name = pair.split(":", 1)
        try:
            uid = int(uid_str.strip().strip("<@!>"))
        except ValueError:
            results.append(f"Skipped `{pair}` - invalid user ID")
            continue
        member = interaction.guild.get_member(uid)
        if not member:
            results.append(f"Skipped `{uid}` - not in server")
            continue
        record = await db.get_member(uid)
        if not record:
            results.append(f"Skipped {member.mention} - not in database")
            continue
        new_rank = get_rank_by_name(rank_name.strip(), record["branch"])
        if not new_rank:
            results.append(f"Skipped {member.mention} - rank `{rank_name.strip()}` not found")
            continue
        old_rank = get_rank_by_role_id(record["rank_role_id"])
        await utils.apply_rank_change(interaction.guild, member, old_rank, new_rank, record["name"])
        await db.upsert_member(uid, interaction.guild.id, record["name"], record["branch"], new_rank.role_id, new_rank.name, new_rank.abbr)
        await db.log_action(interaction.guild.id, uid, interaction.user.id, action_type, reason, old_rank.name if old_rank else None, new_rank.name, old_rank.role_id if old_rank else None, new_rank.role_id)
        results.append(f"{member.mention}: {old_rank.name if old_rank else 'N/A'} -> {new_rank.name}")
    return results


async def setup(bot: commands.Bot):
    await bot.add_cog(PersonnelCog(bot))
