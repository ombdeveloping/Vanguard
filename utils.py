"""
Shared helpers used across cogs.
"""
import logging
from datetime import datetime, timezone

import discord

import config
import database as db
from ranks import Rank, get_rank_by_role_id

logger = logging.getLogger("milbot.utils")

STAFF_TIER = {
    "owner": 3,
    "admin": 2,
    "junior": 1,
    "none": 0,
}


def get_staff_tier(member: discord.Member) -> int:
    """Return the numeric staff tier for a member. Higher is more powerful."""
    role_ids = {r.id for r in member.roles}
    if role_ids & config.OWNER_ROLE_IDS:
        return STAFF_TIER["owner"]
    if role_ids & config.ADMIN_ROLE_IDS:
        return STAFF_TIER["admin"]
    if role_ids & config.JUNIOR_STAFF_ROLE_IDS:
        return STAFF_TIER["junior"]
    return STAFF_TIER["none"]


def is_at_least(member: discord.Member, tier: str) -> bool:
    return get_staff_tier(member) >= STAFF_TIER[tier]


def get_member_rank(member: discord.Member) -> Rank | None:
    for role in member.roles:
        rank = get_rank_by_role_id(role.id)
        if rank:
            return rank
    return None


async def apply_rank_change(
    guild: discord.Guild,
    target: discord.Member,
    old_rank: Rank | None,
    new_rank: Rank,
    name: str,
) -> None:
    """
    Remove the old rank role, add the new rank role, and update the nickname.
    Nickname format: ABBR | Name
    """
    roles_to_remove = []
    if old_rank:
        old_role = guild.get_role(old_rank.role_id)
        if old_role:
            roles_to_remove.append(old_role)

    new_role = guild.get_role(new_rank.role_id)
    if not new_role:
        raise ValueError(f"Role ID {new_rank.role_id} not found in guild for rank {new_rank.name}.")

    if roles_to_remove:
        await target.remove_roles(*roles_to_remove, reason="Rank change")

    await target.add_roles(new_role, reason="Rank change")

    new_nick = f"{new_rank.abbr} | {name}"
    try:
        await target.edit(nick=new_nick, reason="Rank change - nickname update")
    except discord.Forbidden:
        logger.warning("Cannot change nickname for %s (%s) - insufficient permissions", target, target.id)


def format_timestamp(dt: datetime) -> str:
    return discord.utils.format_dt(dt, style="f")


def parse_date(date_str: str) -> datetime | None:
    """Parse DD/MM/YYYY into a timezone-aware UTC datetime. Returns None on failure."""
    try:
        dt = datetime.strptime(date_str.strip(), "%d/%m/%Y")
        return dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


async def send_dm(user: discord.User | discord.Member, embed: discord.Embed) -> bool:
    """Attempt to DM a user. Returns False if DMs are closed."""
    try:
        await user.send(embed=embed)
        return True
    except discord.HTTPException:
        return False


async def post_to_channel(bot: discord.Client, channel_id: int, embed: discord.Embed) -> None:
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except discord.HTTPException:
            logger.warning("Could not find log channel %s", channel_id)
            return
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as exc:
        logger.warning("Failed to post to channel %s: %s", channel_id, exc)
