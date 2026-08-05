"""
Embed builders for all bot responses.
Consistent styling throughout: colour, footer, timestamp.
"""
from datetime import datetime, timezone

import discord

import config
from ranks import Rank


def _base(color: int, title: str | None = None, description: str | None = None) -> discord.Embed:
    embed = discord.Embed(color=color, title=title, description=description, timestamp=discord.utils.utcnow())
    embed.set_footer(text=config.EMBED_FOOTER)
    return embed


def success(title: str, description: str | None = None) -> discord.Embed:
    return _base(config.EMBED_COLOUR_SUCCESS, title, description)


def warning(title: str, description: str | None = None) -> discord.Embed:
    return _base(config.EMBED_COLOUR_WARNING, title, description)


def error(title: str, description: str | None = None) -> discord.Embed:
    return _base(config.EMBED_COLOUR_ERROR, title, description)


def info(title: str, description: str | None = None) -> discord.Embed:
    return _base(config.EMBED_COLOUR_PRIMARY, title, description)


def promotion(
    target: discord.Member,
    moderator: discord.Member,
    old_rank: Rank | None,
    new_rank: Rank,
    reason: str,
) -> discord.Embed:
    embed = _base(config.EMBED_COLOUR_SUCCESS, "Promotion")
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Personnel", value=f"{target.mention}\n`{target.id}`", inline=True)
    embed.add_field(name="Branch", value=new_rank.branch.title(), inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    embed.add_field(name="Previous Rank", value=old_rank.name if old_rank else "N/A", inline=True)
    embed.add_field(name="New Rank", value=new_rank.name, inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)
    embed.add_field(name="Authorised by", value=moderator.mention, inline=True)
    return embed


def demotion(
    target: discord.Member,
    moderator: discord.Member,
    old_rank: Rank | None,
    new_rank: Rank,
    reason: str,
) -> discord.Embed:
    embed = _base(config.EMBED_COLOUR_WARNING, "Demotion")
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Personnel", value=f"{target.mention}\n`{target.id}`", inline=True)
    embed.add_field(name="Branch", value=new_rank.branch.title(), inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    embed.add_field(name="Previous Rank", value=old_rank.name if old_rank else "N/A", inline=True)
    embed.add_field(name="New Rank", value=new_rank.name, inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)
    embed.add_field(name="Authorised by", value=moderator.mention, inline=True)
    return embed


def moderation_action(
    action_type: str,
    target: discord.Member,
    moderator: discord.Member,
    reason: str,
    extra_fields: list[tuple[str, str, bool]] | None = None,
) -> discord.Embed:
    color = config.EMBED_COLOUR_ERROR if action_type in ("fire", "ban", "strike") else config.EMBED_COLOUR_WARNING
    embed = _base(color, action_type.title())
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Personnel", value=f"{target.mention}\n`{target.id}`", inline=True)
    embed.add_field(name="Authorised by", value=moderator.mention, inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)
    if extra_fields:
        for name, value, inline in extra_fields:
            embed.add_field(name=name, value=value, inline=inline)
    return embed


def profile(
    member: discord.Member,
    record: dict,
    awards: list,
    notes: list,
    history: list,
) -> discord.Embed:
    embed = _base(config.EMBED_COLOUR_PRIMARY, "Personnel Profile")
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="Name", value=record["name"], inline=True)
    embed.add_field(name="Branch", value=record["branch"].title(), inline=True)
    embed.add_field(name="Rank", value=record["rank_name"], inline=True)

    status_parts = []
    if record["is_suspended"]:
        status_parts.append("Suspended")
    if record["is_on_loa"]:
        status_parts.append("LOA")
    if record["is_inactive"]:
        status_parts.append("Inactive")
    embed.add_field(name="Status", value=", ".join(status_parts) if status_parts else "Active", inline=True)
    embed.add_field(name="Warnings", value=str(record["warning_count"]), inline=True)
    embed.add_field(name="Strikes", value=str(record["strike_count"]), inline=True)
    embed.add_field(name="Joined", value=discord.utils.format_dt(record["joined_at"], "D"), inline=True)

    if awards:
        embed.add_field(
            name=f"Awards ({len(awards)})",
            value=", ".join(a["award_name"] for a in awards),
            inline=False,
        )
    if history:
        recent = history[0]
        embed.add_field(
            name="Last Action",
            value=f"{recent['action_type'].title()} - {discord.utils.format_dt(recent['created_at'], 'R')}",
            inline=False,
        )
    return embed


def recommendation(
    target: discord.Member,
    recommender: discord.Member,
    current_rank: str,
    suggested_rank: str,
    reason: str,
) -> discord.Embed:
    embed = _base(config.EMBED_COLOUR_PRIMARY, "Promotion Recommendation")
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Personnel", value=f"{target.mention}\n`{target.id}`", inline=True)
    embed.add_field(name="Recommended by", value=recommender.mention, inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    embed.add_field(name="Current Rank", value=current_rank, inline=True)
    embed.add_field(name="Suggested Rank", value=suggested_rank, inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)
    return embed


def loa_notice(
    target: discord.Member,
    end_date: datetime,
    reason: str,
    flagged: bool,
) -> discord.Embed:
    color = config.EMBED_COLOUR_WARNING if flagged else config.EMBED_COLOUR_PRIMARY
    embed = _base(color, "Leave of Absence")
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Personnel", value=f"{target.mention}\n`{target.id}`", inline=True)
    embed.add_field(name="Return Date", value=discord.utils.format_dt(end_date, "D"), inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)
    if flagged:
        embed.add_field(
            name="Review Required",
            value="This LOA exceeds 14 days and requires human review.",
            inline=False,
        )
    return embed


def inspection_result(
    target: discord.Member,
    rank_ok: bool,
    nick_ok: bool,
    status_ok: bool,
    expected_nick: str,
    actual_nick: str | None,
) -> discord.Embed:
    all_ok = rank_ok and nick_ok and status_ok
    embed = _base(
        config.EMBED_COLOUR_SUCCESS if all_ok else config.EMBED_COLOUR_WARNING,
        "Inspection Report",
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Personnel", value=target.mention, inline=False)
    embed.add_field(name="Rank Role", value="Pass" if rank_ok else "FAIL - no rank role assigned", inline=True)
    embed.add_field(name="Nickname", value="Pass" if nick_ok else f"FAIL\nExpected: `{expected_nick}`\nActual: `{actual_nick or 'none'}`", inline=True)
    embed.add_field(name="Status", value="Pass" if status_ok else "FAIL - suspended or inactive", inline=True)
    return embed


def audit_report(stats: list, period: str = "last 24 hours") -> discord.Embed:
    embed = _base(config.EMBED_COLOUR_PRIMARY, f"Audit Report - {period}")
    if not stats:
        embed.description = "No actions recorded in this period."
    else:
        total = sum(row["total"] for row in stats)
        embed.add_field(name="Total Actions", value=str(total), inline=False)
        for row in stats:
            embed.add_field(name=row["action_type"].title(), value=str(row["total"]), inline=True)
    return embed


def event_embed(branch: str, event_name: str, description: str, organiser: discord.Member) -> discord.Embed:
    color = config.EMBED_COLOUR_PRIMARY
    embed = _base(color, f"{branch.title()} - {event_name}")
    embed.description = description
    embed.add_field(name="Branch", value=branch.title(), inline=True)
    embed.add_field(name="Hosted by", value=organiser.mention, inline=True)
    return embed
