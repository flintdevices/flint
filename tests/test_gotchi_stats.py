import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.hal.factory import get_hal
from flint.core.context import FlintContext


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def test_load_returns_defaults_when_empty(ctx):
    from flint.gotchi.stats import load_stats
    s = load_stats(ctx.hal, ctx)
    assert s.lifetime_sessions == 0
    assert s.lifetime_tool_calls == 0
    assert s.streak == 0
    assert s.last_session_date == ""


def test_save_and_reload_round_trips(ctx):
    from flint.gotchi.stats import GotchiStats, load_stats, save_stats
    original = GotchiStats(
        lifetime_sessions=5,
        lifetime_tool_calls=200,
        streak=3,
        last_session_date="2026-06-10",
    )
    save_stats(ctx.hal, ctx, original)
    loaded = load_stats(ctx.hal, ctx)
    assert loaded.lifetime_sessions == 5
    assert loaded.lifetime_tool_calls == 200
    assert loaded.streak == 3
    assert loaded.last_session_date == "2026-06-10"


def test_tier_for_egg():
    from flint.gotchi.stats import tier_for
    assert tier_for(0) == 0
    assert tier_for(99) == 0


def test_tier_for_chick():
    from flint.gotchi.stats import tier_for
    assert tier_for(100) == 1
    assert tier_for(499) == 1


def test_tier_for_claude():
    from flint.gotchi.stats import tier_for
    assert tier_for(500) == 2
    assert tier_for(1999) == 2


def test_tier_for_legend():
    from flint.gotchi.stats import tier_for
    assert tier_for(2000) == 3


def test_start_session_new_day_increments_sessions():
    from flint.gotchi.stats import GotchiStats, start_session
    s = GotchiStats()
    result = start_session(s, "2026-06-17")
    assert result.lifetime_sessions == 1
    assert result.last_session_date == "2026-06-17"
    assert result.streak == 1


def test_start_session_same_day_is_idempotent():
    from flint.gotchi.stats import GotchiStats, start_session
    s = GotchiStats(lifetime_sessions=1, streak=2, last_session_date="2026-06-17")
    result = start_session(s, "2026-06-17")
    assert result.lifetime_sessions == 1
    assert result.streak == 2


def test_start_session_yesterday_increments_streak():
    from flint.gotchi.stats import GotchiStats, start_session
    s = GotchiStats(lifetime_sessions=3, streak=2, last_session_date="2026-06-16")
    result = start_session(s, "2026-06-17")
    assert result.streak == 3
    assert result.lifetime_sessions == 4


def test_start_session_gap_resets_streak():
    from flint.gotchi.stats import GotchiStats, start_session
    s = GotchiStats(lifetime_sessions=5, streak=10, last_session_date="2026-06-10")
    result = start_session(s, "2026-06-17")
    assert result.streak == 1
    assert result.lifetime_sessions == 6


def test_end_session_adds_tool_calls():
    from flint.gotchi.stats import GotchiStats, end_session
    s = GotchiStats(lifetime_tool_calls=100)
    result = end_session(s, tool_calls=23)
    assert result.lifetime_tool_calls == 123
