"""
Rank definitions for Army and Air Force.

Role IDs are loaded from environment variables at startup via load_ranks().
The promotion order is determined by list position (index 0 = highest).

Format in env vars:
  ARMY_RANKS=role_id:Name:ABBR,role_id:Name:ABBR,...
  AIRFORCE_RANKS=role_id:Name:ABBR,role_id:Name:ABBR,...

Example:
  ARMY_RANKS=111:General of the Army:GEN,222:Colonel:COL,...
"""
import os
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Rank:
    role_id: int
    name: str
    abbr: str
    branch: str
    order: int  # lower = higher rank


_army_ranks: list[Rank] = []
_airforce_ranks: list[Rank] = []


def _parse_rank_env(var_name: str, branch: str) -> list[Rank]:
    raw = os.environ.get(var_name, "").strip()
    if not raw:
        print(f"[FATAL] {var_name} is not set.", file=sys.stderr)
        raise SystemExit(1)
    ranks = []
    for order, segment in enumerate(raw.split(",")):
        segment = segment.strip()
        parts = segment.split(":")
        if len(parts) != 3:
            print(f"[FATAL] {var_name} segment {segment!r} must be role_id:Name:ABBR", file=sys.stderr)
            raise SystemExit(1)
        try:
            role_id = int(parts[0].strip())
        except ValueError:
            print(f"[FATAL] {var_name} role_id {parts[0]!r} is not an integer", file=sys.stderr)
            raise SystemExit(1)
        ranks.append(Rank(role_id=role_id, name=parts[1].strip(), abbr=parts[2].strip(), branch=branch, order=order))
    return ranks


def load_ranks() -> None:
    global _army_ranks, _airforce_ranks
    _army_ranks = _parse_rank_env("ARMY_RANKS", "army")
    _airforce_ranks = _parse_rank_env("AIRFORCE_RANKS", "airforce")


def get_all_ranks(branch: str) -> list[Rank]:
    return _army_ranks if branch == "army" else _airforce_ranks


def get_rank_by_role_id(role_id: int) -> Rank | None:
    for rank in _army_ranks + _airforce_ranks:
        if rank.role_id == role_id:
            return rank
    return None


def get_rank_by_name(name: str, branch: str) -> Rank | None:
    ranks = get_all_ranks(branch)
    name_lower = name.lower()
    for rank in ranks:
        if rank.name.lower() == name_lower:
            return rank
    return None


def get_rank_role_ids(branch: str) -> set[int]:
    return {r.role_id for r in get_all_ranks(branch)}


def all_rank_role_ids() -> set[int]:
    return {r.role_id for r in _army_ranks + _airforce_ranks}


def is_higher_or_equal(rank_a: Rank, rank_b: Rank) -> bool:
    """True if rank_a is higher than or equal in seniority to rank_b."""
    return rank_a.order <= rank_b.order


def rank_names_for_autocomplete(branch: str) -> list[str]:
    return [r.name for r in get_all_ranks(branch)]
