import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock

import pytest

from pixie.keys import KEY1, KEY2, KEY3
from tools.badusb._config import BadKbConfig
from tools.badusb.badkb_settings import BadKbSettingsTool


class _FakeStore:
    """In-memory stand-in for BadKbConfigStore, isolated per test."""

    def __init__(self, cfg: BadKbConfig | None = None) -> None:
        self._cfg = cfg or BadKbConfig()
        self.saved: list[BadKbConfig] = []

    def load(self) -> BadKbConfig:
        return self._cfg

    def save(self, cfg: BadKbConfig) -> None:
        self.saved.append(cfg)
        self._cfg = cfg


@pytest.fixture
def store() -> _FakeStore:
    return _FakeStore()


@pytest.fixture
def tool(store):
    t = BadKbSettingsTool(config_store=store)
    ctx = MagicMock()
    t.init(ctx)
    t._ctx = ctx
    return t


def test_initial_values_loaded_from_store():
    cfg = BadKbConfig(manufacturer="acme", product="acme kb", vid="dead", pid="beef")
    store = _FakeStore(cfg)
    t = BadKbSettingsTool(config_store=store)
    t.init(MagicMock())
    assert t.values["manufacturer"] == "acme"
    assert t.values["product"] == "acme kb"
    assert t.values["vid"] == "dead"
    assert t.values["pid"] == "beef"


def test_action_labels_fit_slots(tool):
    labels = tool._action_labels()
    assert labels == ["Save", "Rand", "Reset"]


def test_randomize_changes_vid_and_pid(tool):
    before = (tool.values["vid"], tool.values["pid"])
    tool.on_key(tool._ctx, KEY2)
    after = (tool.values["vid"], tool.values["pid"])
    assert after != before
    assert len(after[0]) == 4 and len(after[1]) == 4


def test_save_persists_config_and_returns_back(tool, store):
    tool.set_value("manufacturer", "acme")
    result = tool.on_key(tool._ctx, KEY1)
    assert result == "BACK"
    assert store.saved[-1].manufacturer == "acme"


def test_save_calls_hal_configure_gadget(tool):
    tool.set_value("manufacturer", "acme")
    tool.set_value("product", "acme kb")
    tool.set_value("vid", "dead")
    tool.set_value("pid", "beef")
    tool.on_key(tool._ctx, KEY1)
    tool._ctx.hal.hid_configure_gadget.assert_called_once_with("acme", "acme kb", "dead", "beef")


def test_restore_defaults_opens_confirmation_modal(tool):
    tool.on_key(tool._ctx, KEY3)
    assert tool._modal is not None and tool._modal.active


def test_restore_defaults_confirmed_resets_values(tool):
    tool.set_value("manufacturer", "acme")
    tool.on_key(tool._ctx, KEY3)
    tool.on_key(tool._ctx, "OK")  # confirm (focus starts on YES/confirm)
    assert tool.values["manufacturer"] == BadKbConfig().manufacturer


def test_restore_defaults_cancelled_keeps_values(tool):
    tool.set_value("manufacturer", "acme")
    tool.on_key(tool._ctx, KEY3)
    tool.on_key(tool._ctx, "BACK")  # cancel
    assert tool.values["manufacturer"] == "acme"


def test_render_does_not_crash(tool):
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_invalid_vid_shows_modal_instead_of_crashing(tool):
    tool.set_value("vid", "zz")  # not valid 4-hex — mock HAL accepts anything, so
    # exercise the real validation path via the HAL stub raising instead.
    tool._ctx.hal.hid_configure_gadget.side_effect = ValueError("invalid pid")
    result = tool.on_key(tool._ctx, KEY1)
    assert result is None
    assert tool._modal is not None and tool._modal.active
