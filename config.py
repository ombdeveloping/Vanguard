"""
Runtime configuration loaded entirely from environment variables.

All IDs are comma-separated integers. All booleans are "true"/"false".
The bot will refuse to start if required values are missing.
"""
import os
import sys
from typing import Optional


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"[FATAL] Required environment variable {name} is not set.", file=sys.stderr)
        raise SystemExit(1)
    return value


def _optional(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _parse_ids(name: str, required: bool = False) -> set[int]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        if required:
            print(f"[FATAL] Required environment variable {name} is not set.", file=sys.stderr)
            raise SystemExit(1)
        return set()
    try:
        return {int(x.strip()) for x in raw.split(",") if x.strip()}
    except ValueError:
        print(f"[FATAL] {name} must be comma-separated integers. Got: {raw!r}", file=sys.stderr)
        raise SystemExit(1)


def _parse_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        print(f"[FATAL] {name} must be an integer. Got: {raw!r}", file=sys.stderr)
        raise SystemExit(1)


# ── Required ──────────────────────────────────────────────────────────────────

BOT_TOKEN: str = _require("BOT_TOKEN")
DATABASE_URL: str = _require("DATABASE_URL")

# ── Guild ─────────────────────────────────────────────────────────────────────

GUILD_ID: int = int(_require("GUILD_ID"))

# ── Branch roles (assigned on /verify) ───────────────────────────────────────

ARMY_MEMBER_ROLE_ID: int = int(_require("ARMY_MEMBER_ROLE_ID"))
AIRFORCE_MEMBER_ROLE_ID: int = int(_require("AIRFORCE_MEMBER_ROLE_ID"))
CREW_ROLE_ID: int = int(_require("CREW_ROLE_ID"))          # given on /autorole
VERIFIED_ROLE_ID: int = int(_require("VERIFIED_ROLE_ID"))

# ── Status roles ──────────────────────────────────────────────────────────────

SUSPENDED_ROLE_ID: int = int(_require("SUSPENDED_ROLE_ID"))
LOA_ROLE_ID: int = int(_require("LOA_ROLE_ID"))
INACTIVE_ROLE_ID: int = int(_require("INACTIVE_ROLE_ID"))

# ── Staff permission tiers ───────────────────────────────────────────────────
# Owner > Admin > Junior. Each tier inherits permissions from tiers below it.

OWNER_ROLE_IDS: set[int] = _parse_ids("OWNER_ROLE_IDS", required=True)
ADMIN_ROLE_IDS: set[int] = _parse_ids("ADMIN_ROLE_IDS", required=True)
JUNIOR_STAFF_ROLE_IDS: set[int] = _parse_ids("JUNIOR_STAFF_ROLE_IDS", required=True)

# ── Log channels ──────────────────────────────────────────────────────────────

PROMOTION_LOG_CHANNEL_ID: int = int(_require("PROMOTION_LOG_CHANNEL_ID"))
DEMOTION_LOG_CHANNEL_ID: int = int(_require("DEMOTION_LOG_CHANNEL_ID"))
MODERATION_LOG_CHANNEL_ID: int = int(_require("MODERATION_LOG_CHANNEL_ID"))
TRANSFER_LOG_CHANNEL_ID: int = int(_require("TRANSFER_LOG_CHANNEL_ID"))
AWARD_LOG_CHANNEL_ID: int = int(_require("AWARD_LOG_CHANNEL_ID"))
LOA_LOG_CHANNEL_ID: int = int(_require("LOA_LOG_CHANNEL_ID"))
INACTIVITY_LOG_CHANNEL_ID: int = int(_require("INACTIVITY_LOG_CHANNEL_ID"))
AUDIT_LOG_CHANNEL_ID: int = int(_require("AUDIT_LOG_CHANNEL_ID"))
RECOMMEND_CHANNEL_ID: int = int(_require("RECOMMEND_CHANNEL_ID"))
EVENT_CHANNEL_ID: int = int(_require("EVENT_CHANNEL_ID"))

# ── Embed style ───────────────────────────────────────────────────────────────

EMBED_COLOUR_PRIMARY: int = int(_optional("EMBED_COLOUR_PRIMARY", "0x2B2D31").replace("0x", ""), 16)
EMBED_COLOUR_SUCCESS: int = int(_optional("EMBED_COLOUR_SUCCESS", "0x16A34A").replace("0x", ""), 16)
EMBED_COLOUR_WARNING: int = int(_optional("EMBED_COLOUR_WARNING", "0xD97706").replace("0x", ""), 16)
EMBED_COLOUR_ERROR: int = int(_optional("EMBED_COLOUR_ERROR", "0xDC2626").replace("0x", ""), 16)
EMBED_FOOTER: str = _optional("EMBED_FOOTER", "Military Operations Bot")

# ── Behaviour ─────────────────────────────────────────────────────────────────

INACTIVITY_DAYS: int = _parse_int("INACTIVITY_DAYS", 7)
LOA_REVIEW_DAYS: int = _parse_int("LOA_REVIEW_DAYS", 14)
STRIKE_AUTO_SUSPEND_COUNT: int = _parse_int("STRIKE_AUTO_SUSPEND_COUNT", 3)
