"""Screen-state-machine contract for the BadUSB tool: navigation and key
handling, mocked HAL. Follows the same shape as tests covering
tools/rf/subghz.py's Home/Browse/Download screens."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock

from tools.badusb.badusb import BadUsbTool


@pytest.fixture
def tool(tmp_path):
    from tools.badusb._library import PayloadLibrary

    t = BadUsbTool(library=PayloadLibrary(root=tmp_path))
    ctx = MagicMock()
    ctx.hal.hid_inject = MagicMock()
    t.init(ctx)
    t._ctx = ctx
    return t


def test_starts_on_home_screen(tool):
    assert tool._screen == "home"


def test_home_select_opens_browse(tool):
    tool.on_key(tool._ctx, "OK")           # Home has one row today: "Payloads"
    assert tool._screen == "browse"


def test_back_from_browse_returns_home(tool):
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "BACK")
    assert tool._screen == "home"


def test_running_a_payload_calls_hid_inject(tool, tmp_path):
    payload = tool._lib.user_root / "test.txt"
    payload.write_text("STRING hi\nENTER\n")
    tool._open_payload(payload)
    assert tool._screen == "run"
    tool._run_worker(tool._gen, payload)
    tool._ctx.hal.hid_inject.assert_any_call("STRING hi", layout="us")
    tool._ctx.hal.hid_inject.assert_any_call("ENTER", layout="us")


def test_deinit_is_idempotent(tool):
    tool.deinit(tool._ctx)
    tool.deinit(tool._ctx)   # must not raise
