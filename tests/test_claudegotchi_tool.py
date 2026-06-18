import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from unittest.mock import patch
from PIL import Image, ImageDraw
from flint.hal.factory import get_hal
from flint.core.context import FlintContext


@pytest.fixture(autouse=True, scope="module")
def _no_runtime_servers():
    """Prevent ClaudegotchiTool.init() from binding real TCP ports during tests."""
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    with patch.object(CLAUDEGOTCHI_RUNTIME, "start"), \
         patch.object(CLAUDEGOTCHI_RUNTIME, "stop"):
        yield


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _tool():
    from tools.companion.claudegotchi import ClaudegotchiTool
    return ClaudegotchiTool()


def test_init_completes_under_16ms(ctx):
    tool = _tool()
    t0 = time.perf_counter()
    tool.init(ctx)
    elapsed = (time.perf_counter() - t0) * 1000
    tool.deinit(ctx)
    assert elapsed < 16, f"init took {elapsed:.1f}ms"


def test_deinit_is_idempotent(ctx):
    tool = _tool()
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_back_returns_back(ctx):
    tool = _tool()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    tool.deinit(ctx)
    assert result == "BACK"


def test_right_cycles_screens(ctx):
    tool = _tool()
    tool.init(ctx)
    assert tool._screen == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 1
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 2
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 0
    tool.deinit(ctx)


def test_left_cycles_screens_backwards(ctx):
    tool = _tool()
    tool.init(ctx)
    tool.on_key(ctx, "LEFT")
    assert tool._screen == 2
    tool.deinit(ctx)


def test_render_screen_a_does_not_crash(ctx):
    tool = _tool()
    tool.init(ctx)
    tool._screen = 0
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_screen_b_does_not_crash(ctx):
    tool = _tool()
    tool.init(ctx)
    tool._screen = 1
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    tool.render(draw, img)
    tool.deinit(ctx)



def test_device_ip_called_once_not_per_frame(ctx):
    """Regression: device_ip() + QR were re-generated on every render() call (blocking I/O)."""
    from unittest.mock import patch
    tool = _tool()
    tool.init(ctx)
    tool._screen = 2
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    call_count = []
    with patch("flint.web.claudegotchi.device_ip", side_effect=lambda: call_count.append(1) or "1.2.3.4"):
        for _ in range(3):
            tool.render(draw, img)
    assert len(call_count) == 1, f"device_ip() called {len(call_count)} times across 3 frames; expected 1"
    tool.deinit(ctx)


def test_tcp_error_visible_on_status_screen(ctx):
    """Regression: TCP errors were stored in _error but never shown on screen."""
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    from flint.display.config import ScaledDraw
    tool = _tool()
    tool.init(ctx)
    tool._screen = 0
    CLAUDEGOTCHI_RUNTIME._error = "Address already in use"
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    # Some pixel in the content area below the header must be non-black to show the error.
    # We check a wide band below the header (y=20..60) where the error text should appear.
    # BG_PRIMARY is (13,13,26); error text is ERROR=(255,59,92).
    # Look for pixels with high red channel (error color) in the status content area.
    content_pixels = [img.getpixel((x, y)) for y in range(20, 80) for x in range(120, 320)]
    red_pixels = [p for p in content_pixels if p[0] > 200 and p[1] < 100]
    CLAUDEGOTCHI_RUNTIME._error = None
    assert red_pixels, "TCP error text not rendered in red — _error is set but never displayed"
    tool.deinit(ctx)


def test_install_url_uses_web_runtime_port(ctx):
    """Regression: install URL had port hardcoded to 8080 regardless of FLINT_WEB_PORT."""
    from unittest.mock import patch
    from flint.web.runtime import RUNTIME as WEB_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._screen = 2
    # Reset cached IP so it re-derives in this test
    tool._install_ip = ""
    tool._qr_img = None
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    # Simulate web server running on port 9090
    original_port = WEB_RUNTIME.port
    WEB_RUNTIME.port = 9090
    urls = []
    def _capture_url(url):
        urls.append(url)
        return None
    tool._make_qr = _capture_url
    with patch("flint.web.claudegotchi.device_ip", return_value="10.0.0.1"):
        tool.render(draw, img)
    WEB_RUNTIME.port = original_port
    assert urls, "URL not captured"
    assert ":9090/" in urls[0], f"Expected port 9090 in URL, got: {urls[0]}"
    tool.deinit(ctx)


def test_screen_label_is_visible(ctx):
    """Regression: screen label was drawn at x=w-4 (left-anchored, entirely off-screen)."""
    from flint.display.config import ScaledDraw
    tool = _tool()
    tool.init(ctx)
    tool._screen = 0
    # Use a black background so we can detect the "Status" label in the header.
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    # After render, crop header row and black out the title text area (x=0..100)
    # to isolate the right-side screen label from "Claudegotchi" on the left.
    header_pixels = [img.getpixel((x, 8)) for x in range(200, 316)]
    non_black = [p for p in header_pixels if any(c > 30 for c in p)]
    assert non_black, "Screen label not visible — likely drawn off-screen at x=w-4 (left-anchor)"
    tool.deinit(ctx)


def test_approval_overlay_renders_when_pending(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    from flint.display.config import ScaledDraw
    tool = _tool()
    tool.init(ctx)
    CLAUDEGOTCHI_RUNTIME._approval_pending = True
    CLAUDEGOTCHI_RUNTIME._approval_context = "Edit: main.py"
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    CLAUDEGOTCHI_RUNTIME._approval_pending = False
    CLAUDEGOTCHI_RUNTIME._approval_context = ""
    centre_pixels = [img.getpixel((x, y)) for y in range(20, 100) for x in range(80, 280)]
    assert any(any(c > 30 for c in p) for p in centre_pixels), "Approval overlay rendered nothing"
    tool.deinit(ctx)


def test_ok_key_calls_respond_approval_true(ctx):
    from unittest.mock import patch
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CLAUDEGOTCHI_RUNTIME._approval_pending = True
    with patch.object(CLAUDEGOTCHI_RUNTIME, "respond_approval") as mock_respond:
        result = tool.on_key(ctx, "OK")
        mock_respond.assert_called_once_with(True)
    assert result is None, "on_key must not exit during approval"
    CLAUDEGOTCHI_RUNTIME._approval_pending = False
    tool.deinit(ctx)


def test_back_key_during_approval_denies_not_exits(ctx):
    from unittest.mock import patch
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CLAUDEGOTCHI_RUNTIME._approval_pending = True
    with patch.object(CLAUDEGOTCHI_RUNTIME, "respond_approval") as mock_respond:
        result = tool.on_key(ctx, "BACK")
        mock_respond.assert_called_once_with(False)
    assert result is None, "BACK during approval must deny, not exit"
    CLAUDEGOTCHI_RUNTIME._approval_pending = False
    tool.deinit(ctx)


def test_back_key_outside_approval_exits(ctx):
    tool = _tool()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_deinit_resets_cached_install_ip_and_qr():
    tool = _tool()
    tool._install_ip = "192.168.1.10"
    tool._install_url = "http://192.168.1.10:8080/claudegotchi/install.sh"
    tool._qr_img = object()  # sentinel — any non-None value
    tool.deinit(FlintContext(hal=get_hal()))
    assert tool._install_ip == "", "deinit() must reset _install_ip to '' so re-entry picks up new IP"
    assert tool._qr_img is None, "deinit() must reset _qr_img to None so QR is regenerated on re-entry"


def test_install_sh_contains_permission_hook():
    from flint.web.claudegotchi import install_sh
    content = install_sh("10.0.0.1").decode()
    assert "permission-hook.py" in content, "install.sh must write the permission hook script"
    assert "PermissionRequest" in content, "install.sh must register a PermissionRequest hook"
    assert "7802" in content, "permission hook must connect to approval port 7802"


def test_resolve_state_approval_takes_priority(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CLAUDEGOTCHI_RUNTIME._approval_pending = True
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    CLAUDEGOTCHI_RUNTIME._approval_pending = False
    tool.deinit(ctx)
    assert state == "approval"


def test_resolve_state_working_on_new_tool(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "old_tool"
    tool._last_tool_time = time.monotonic()
    CLAUDEGOTCHI_RUNTIME._last_tool = "new_tool"
    CLAUDEGOTCHI_RUNTIME._running = True
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    CLAUDEGOTCHI_RUNTIME._last_tool = ""
    CLAUDEGOTCHI_RUNTIME._running = False
    tool.deinit(ctx)
    assert state == "working"


def test_resolve_state_thinking_after_3s(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "some_tool"
    tool._last_tool_time = time.monotonic() - 4.0
    CLAUDEGOTCHI_RUNTIME._last_tool = "some_tool"
    CLAUDEGOTCHI_RUNTIME._running = True
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    CLAUDEGOTCHI_RUNTIME._last_tool = ""
    CLAUDEGOTCHI_RUNTIME._running = False
    tool.deinit(ctx)
    assert state == "thinking"


def test_resolve_state_happy_on_tier_up(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    from unittest.mock import PropertyMock, patch
    tool = _tool()
    tool.init(ctx)
    tool._prev_tier = 0
    with patch.object(type(CLAUDEGOTCHI_RUNTIME), "tier", new_callable=PropertyMock, return_value=1):
        state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    tool.deinit(ctx)
    assert state == "happy"


def test_resolve_state_idle_default(ctx):
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_time = time.monotonic() - 4.0
    state = tool._resolve_state(CLAUDEGOTCHI_RUNTIME)
    tool.deinit(ctx)
    assert state == "idle"
