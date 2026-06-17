from __future__ import annotations
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.core.context import FlintContext

_TOOL_ID = "claudegotchi"


@dataclass(frozen=True)
class GotchiStats:
    lifetime_sessions: int = 0
    lifetime_tool_calls: int = 0
    streak: int = 0
    last_session_date: str = ""


def load_stats(hal: "FlintHAL", ctx: "FlintContext") -> GotchiStats:
    def _int(key: str) -> int:
        v = hal.storage_get(ctx, _TOOL_ID, key)
        return int(v) if v is not None else 0

    return GotchiStats(
        lifetime_sessions=_int("lifetime_sessions"),
        lifetime_tool_calls=_int("lifetime_tool_calls"),
        streak=_int("streak"),
        last_session_date=hal.storage_get(ctx, _TOOL_ID, "last_session_date") or "",
    )


def save_stats(hal: "FlintHAL", ctx: "FlintContext", stats: GotchiStats) -> None:
    hal.storage_set(ctx, _TOOL_ID, "lifetime_sessions", str(stats.lifetime_sessions))
    hal.storage_set(ctx, _TOOL_ID, "lifetime_tool_calls", str(stats.lifetime_tool_calls))
    hal.storage_set(ctx, _TOOL_ID, "streak", str(stats.streak))
    hal.storage_set(ctx, _TOOL_ID, "last_session_date", stats.last_session_date)


def start_session(stats: GotchiStats, today: str) -> GotchiStats:
    if stats.last_session_date == today:
        return stats

    last = stats.last_session_date
    if last:
        yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
        new_streak = stats.streak + 1 if last == yesterday else 1
    else:
        new_streak = 1

    return replace(
        stats,
        lifetime_sessions=stats.lifetime_sessions + 1,
        streak=new_streak,
        last_session_date=today,
    )


def end_session(stats: GotchiStats, tool_calls: int) -> GotchiStats:
    return replace(stats, lifetime_tool_calls=stats.lifetime_tool_calls + tool_calls)


def tier_for(lifetime_tool_calls: int) -> int:
    if lifetime_tool_calls >= 2000:
        return 3
    if lifetime_tool_calls >= 500:
        return 2
    if lifetime_tool_calls >= 100:
        return 1
    return 0
