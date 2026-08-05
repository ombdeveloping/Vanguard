"""
PostgreSQL database layer using asyncpg.

Tables are created on startup. All personnel actions are permanently recorded.
"""
import logging
from datetime import datetime, timezone
from typing import Optional

import asyncpg

from config import DATABASE_URL

logger = logging.getLogger("milbot.db")

_pool: asyncpg.Pool | None = None


SCHEMA = """
CREATE TABLE IF NOT EXISTS personnel (
    user_id         BIGINT PRIMARY KEY,
    guild_id        BIGINT NOT NULL,
    name            TEXT NOT NULL,
    branch          TEXT NOT NULL CHECK (branch IN ('army', 'airforce')),
    rank_role_id    BIGINT NOT NULL,
    rank_name       TEXT NOT NULL,
    rank_abbr       TEXT NOT NULL,
    joined_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active_at  TIMESTAMPTZ,
    is_suspended    BOOLEAN NOT NULL DEFAULT FALSE,
    is_on_loa       BOOLEAN NOT NULL DEFAULT FALSE,
    is_inactive     BOOLEAN NOT NULL DEFAULT FALSE,
    strike_count    INT NOT NULL DEFAULT 0,
    warning_count   INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS actions (
    id              SERIAL PRIMARY KEY,
    guild_id        BIGINT NOT NULL,
    target_id       BIGINT NOT NULL,
    moderator_id    BIGINT NOT NULL,
    action_type     TEXT NOT NULL,
    reason          TEXT,
    old_rank_name   TEXT,
    new_rank_name   TEXT,
    old_rank_role_id BIGINT,
    new_rank_role_id BIGINT,
    metadata        JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_actions_target ON actions (target_id);
CREATE INDEX IF NOT EXISTS idx_actions_guild  ON actions (guild_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_actions_type   ON actions (guild_id, action_type, created_at DESC);

CREATE TABLE IF NOT EXISTS loas (
    id              SERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL,
    guild_id        BIGINT NOT NULL,
    reason          TEXT,
    start_date      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    end_date        TIMESTAMPTZ NOT NULL,
    ended_early     BOOLEAN NOT NULL DEFAULT FALSE,
    review_flagged  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS awards (
    id              SERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL,
    guild_id        BIGINT NOT NULL,
    award_role_id   BIGINT NOT NULL,
    award_name      TEXT NOT NULL,
    awarded_by      BIGINT NOT NULL,
    reason          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS recommendations (
    id              SERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL,
    guild_id        BIGINT NOT NULL,
    recommended_by  BIGINT NOT NULL,
    current_rank    TEXT NOT NULL,
    suggested_rank  TEXT NOT NULL,
    reason          TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS notes (
    id              SERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL,
    guild_id        BIGINT NOT NULL,
    author_id       BIGINT NOT NULL,
    content         TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS message_activity (
    user_id         BIGINT NOT NULL,
    guild_id        BIGINT NOT NULL,
    last_message_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (user_id, guild_id)
);
"""


async def connect() -> None:
    global _pool
    _pool = await asyncpg.create_pool(DATABASE_URL, min_size=2, max_size=10)
    async with _pool.acquire() as conn:
        await conn.execute(SCHEMA)
    logger.info("Database connected.")


async def close() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database not connected.")
    return _pool


# ── Personnel ─────────────────────────────────────────────────────────────────

async def get_member(user_id: int) -> asyncpg.Record | None:
    async with pool().acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM personnel WHERE user_id = $1", user_id
        )


async def upsert_member(
    user_id: int,
    guild_id: int,
    name: str,
    branch: str,
    rank_role_id: int,
    rank_name: str,
    rank_abbr: str,
) -> None:
    async with pool().acquire() as conn:
        await conn.execute(
            """
            INSERT INTO personnel (user_id, guild_id, name, branch, rank_role_id, rank_name, rank_abbr)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (user_id) DO UPDATE SET
                name         = EXCLUDED.name,
                rank_role_id = EXCLUDED.rank_role_id,
                rank_name    = EXCLUDED.rank_name,
                rank_abbr    = EXCLUDED.rank_abbr
            """,
            user_id, guild_id, name, branch, rank_role_id, rank_name, rank_abbr,
        )


async def update_member_field(user_id: int, field: str, value) -> None:
    """Update a single column on the personnel record. field must be a known column name."""
    allowed = {
        "name", "rank_role_id", "rank_name", "rank_abbr",
        "is_suspended", "is_on_loa", "is_inactive",
        "strike_count", "warning_count", "last_active_at",
    }
    if field not in allowed:
        raise ValueError(f"Unknown personnel field: {field}")
    async with pool().acquire() as conn:
        await conn.execute(f"UPDATE personnel SET {field} = $1 WHERE user_id = $2", value, user_id)


# ── Actions ───────────────────────────────────────────────────────────────────

async def log_action(
    guild_id: int,
    target_id: int,
    moderator_id: int,
    action_type: str,
    reason: str | None = None,
    old_rank_name: str | None = None,
    new_rank_name: str | None = None,
    old_rank_role_id: int | None = None,
    new_rank_role_id: int | None = None,
    metadata: dict | None = None,
) -> int:
    import json
    async with pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO actions
                (guild_id, target_id, moderator_id, action_type, reason,
                 old_rank_name, new_rank_name, old_rank_role_id, new_rank_role_id, metadata)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
            RETURNING id
            """,
            guild_id, target_id, moderator_id, action_type, reason,
            old_rank_name, new_rank_name, old_rank_role_id, new_rank_role_id,
            json.dumps(metadata) if metadata else None,
        )
        return row["id"]


async def get_member_history(target_id: int, limit: int = 20) -> list[asyncpg.Record]:
    async with pool().acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM actions WHERE target_id = $1 ORDER BY created_at DESC LIMIT $2",
            target_id, limit,
        )


async def get_action_by_id(action_id: int) -> asyncpg.Record | None:
    async with pool().acquire() as conn:
        return await conn.fetchrow("SELECT * FROM actions WHERE id = $1", action_id)


async def get_daily_stats(guild_id: int) -> list[asyncpg.Record]:
    async with pool().acquire() as conn:
        return await conn.fetch(
            """
            SELECT action_type, COUNT(*) AS total
            FROM actions
            WHERE guild_id = $1 AND created_at >= NOW() - INTERVAL '24 hours'
            GROUP BY action_type
            ORDER BY total DESC
            """,
            guild_id,
        )


# ── LOAs ──────────────────────────────────────────────────────────────────────

async def create_loa(user_id: int, guild_id: int, reason: str, end_date: datetime, review_flagged: bool) -> int:
    async with pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO loas (user_id, guild_id, reason, end_date, review_flagged)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id
            """,
            user_id, guild_id, reason, end_date, review_flagged,
        )
        return row["id"]


async def get_active_loa(user_id: int) -> asyncpg.Record | None:
    async with pool().acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM loas WHERE user_id = $1 AND ended_early = FALSE ORDER BY created_at DESC LIMIT 1",
            user_id,
        )


async def end_loa(loa_id: int, early: bool = False) -> None:
    async with pool().acquire() as conn:
        await conn.execute(
            "UPDATE loas SET ended_early = $1 WHERE id = $2",
            early, loa_id,
        )


# ── Awards ────────────────────────────────────────────────────────────────────

async def add_award(user_id: int, guild_id: int, award_role_id: int, award_name: str, awarded_by: int, reason: str) -> None:
    async with pool().acquire() as conn:
        await conn.execute(
            "INSERT INTO awards (user_id, guild_id, award_role_id, award_name, awarded_by, reason) VALUES ($1,$2,$3,$4,$5,$6)",
            user_id, guild_id, award_role_id, award_name, awarded_by, reason,
        )


async def remove_award(user_id: int, award_role_id: int) -> bool:
    async with pool().acquire() as conn:
        status = await conn.execute(
            "DELETE FROM awards WHERE user_id = $1 AND award_role_id = $2", user_id, award_role_id
        )
        return status != "DELETE 0"


async def get_member_awards(user_id: int) -> list[asyncpg.Record]:
    async with pool().acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM awards WHERE user_id = $1 ORDER BY created_at ASC", user_id
        )


# ── Recommendations ───────────────────────────────────────────────────────────

async def create_recommendation(
    user_id: int, guild_id: int, recommended_by: int,
    current_rank: str, suggested_rank: str, reason: str,
) -> int:
    async with pool().acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO recommendations (user_id, guild_id, recommended_by, current_rank, suggested_rank, reason)
            VALUES ($1,$2,$3,$4,$5,$6)
            RETURNING id
            """,
            user_id, guild_id, recommended_by, current_rank, suggested_rank, reason,
        )
        return row["id"]


# ── Notes ─────────────────────────────────────────────────────────────────────

async def add_note(user_id: int, guild_id: int, author_id: int, content: str) -> None:
    async with pool().acquire() as conn:
        await conn.execute(
            "INSERT INTO notes (user_id, guild_id, author_id, content) VALUES ($1,$2,$3,$4)",
            user_id, guild_id, author_id, content,
        )


async def get_member_notes(user_id: int) -> list[asyncpg.Record]:
    async with pool().acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM notes WHERE user_id = $1 ORDER BY created_at DESC", user_id
        )


# ── Activity ──────────────────────────────────────────────────────────────────

async def update_activity(user_id: int, guild_id: int) -> None:
    async with pool().acquire() as conn:
        await conn.execute(
            """
            INSERT INTO message_activity (user_id, guild_id, last_message_at)
            VALUES ($1, $2, NOW())
            ON CONFLICT (user_id, guild_id) DO UPDATE SET last_message_at = NOW()
            """,
            user_id, guild_id,
        )


async def get_inactive_members(guild_id: int, days: int) -> list[asyncpg.Record]:
    """Returns personnel who have not sent a message in the given number of days."""
    async with pool().acquire() as conn:
        return await conn.fetch(
            """
            SELECT p.user_id, p.name, p.rank_name, p.branch, ma.last_message_at
            FROM personnel p
            LEFT JOIN message_activity ma ON ma.user_id = p.user_id AND ma.guild_id = p.guild_id
            WHERE p.guild_id = $1
              AND p.is_suspended = FALSE
              AND p.is_on_loa = FALSE
              AND (ma.last_message_at IS NULL OR ma.last_message_at < NOW() - ($2 || ' days')::INTERVAL)
            ORDER BY ma.last_message_at ASC NULLS FIRST
            """,
            guild_id, str(days),
        )
