"""SP2: ctx.profile must be wired so HwSettingsBase can offer "Onboard".

Regression driver for the latent bug where FlintContext had no `profile`
attribute, so HwSettingsBase._onboard_pins() always returned None and the
"Onboard" source never appeared in any hardware settings screen.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.config import FLINT_TARGET
from flint.core.context import FlintContext
from flint.hal.boards import select_board
from flint.hal.boards.profile import BoardProfile
from flint.hal.factory import get_hal
from flint.main import build_context


def test_context_profile_defaults_to_none():
    ctx = FlintContext(hal=get_hal())
    assert ctx.profile is None


def test_build_context_sets_board_profile():
    ctx = build_context()
    assert isinstance(ctx.profile, BoardProfile)
    assert ctx.profile is select_board(FLINT_TARGET)


def test_rf_settings_offers_named_onboard_cap_with_wired_profile():
    """With ctx.profile wired, the RF settings screen exposes the named
    onboard cap ("Cap CC1101", ADR-0030) as a source choice.

    Before the wiring, ctx had no profile so _onboard_pins() returned None
    and this choice never appeared on device.
    """
    from tools.rf.rf_settings import RfSettings

    ctx = build_context()
    assert ctx.profile.rf_pins is not None  # emulator profile carries cap pins
    tool = RfSettings()
    tool.init(ctx)
    source_row = tool._rows[0]
    assert "Cap CC1101" in source_row.choices
