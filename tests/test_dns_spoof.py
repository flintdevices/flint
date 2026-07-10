import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.net.dns_spoof import DNSSpoofTool
    return DNSSpoofTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("dns_spoof")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_left_right_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "LEFT")
    tool.on_key(ctx, "RIGHT")
    tool.deinit(ctx)


def test_sites_list_is_populated(tool, ctx):
    """Tool must have at least one phishing site available."""
    # Sites are loaded at module level from the assets directory
    from tools.net.dns_spoof import _SITES
    assert len(_SITES) > 0, "module-level _SITES must not be empty"
    # Tool instance must also expose sites
    tool.init(ctx)
    assert len(tool._sites) > 0, "tool._sites must not be empty after init"
    tool.deinit(ctx)


def test_site_selection_via_param_screen(tool, ctx):
    """ParamScreen must include a site selector with multiple choices."""
    tool.init(ctx)
    ps = tool._param_screen
    assert ps is not None, "_param_screen must be set after init"
    # Find the site param
    site_param = next((p for p in ps._params if p.key == "site"), None)
    assert site_param is not None, "ParamScreen must have a 'site' param"
    assert len(site_param.choices or []) > 0, "site param must have choices"
    tool.deinit(ctx)


def test_not_running_after_init(tool, ctx):
    """Attack must not start automatically on init."""
    tool.init(ctx)
    assert not tool._running
    tool.deinit(ctx)


def test_deinit_stops_running(tool, ctx):
    """deinit must clear _running even if called before start."""
    tool.init(ctx)
    tool._running = True
    tool.deinit(ctx)
    assert not tool._running


def test_render_status_view_does_not_raise(tool, ctx):
    """STATUS view (DetailScreen) renders without error."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._nav_push("STATUS")
    tool._running = False
    tool._iface = "eth0"
    tool._site = "google"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_status_view_running_state(tool, ctx):
    """STATUS view renders in running state without error."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._nav_push("STATUS")
    tool._running = True
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"iface", "site"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    import unittest.mock
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_start_attack") as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_start.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


class _SyncThread:
    """Runs target() synchronously in .start(), for deterministic cli_run tests."""

    def __init__(self, target=None, args=(), daemon=None):
        self._target = target
        self._args = args

    def start(self) -> None:
        if self._target is not None:
            self._target(*self._args)


def test_cli_run_starts_attack_with_args(tool, ctx):
    import unittest.mock

    def fake_start():
        tool._running = False

    events = []
    with unittest.mock.patch.object(tool, "_start_attack", side_effect=fake_start), \
         unittest.mock.patch.object(tool, "_stop_attack") as mock_stop, \
         unittest.mock.patch("tools.net.dns_spoof.threading.Thread", _SyncThread):
        tool.cli_run(ctx, {"iface": "eth1", "site": "instagram"}, events.append, lambda: True)
    assert tool._iface == "eth1"
    assert tool._site == "instagram"
    mock_stop.assert_called_once()
    assert any(e["type"] == "result" for e in events)


def test_cli_run_reports_error_in_result(tool, ctx):
    import unittest.mock

    def fake_start():
        tool._error = "no such interface"
        tool._running = False

    events = []
    with unittest.mock.patch.object(tool, "_start_attack", side_effect=fake_start), \
         unittest.mock.patch.object(tool, "_stop_attack"), \
         unittest.mock.patch("tools.net.dns_spoof.threading.Thread", _SyncThread):
        tool.cli_run(ctx, {}, events.append, lambda: True)
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("no such interface" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["error"] == "no such interface"
