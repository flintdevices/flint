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
    """Prevent CodeGotchiTool.init() from binding real TCP ports during tests."""
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    with patch.object(CODEGOTCHI_RUNTIME, "start"), \
         patch.object(CODEGOTCHI_RUNTIME, "stop"):
        yield


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _tool():
    from tools.companion.codegotchi import CodeGotchiTool
    return CodeGotchiTool()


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
    assert tool._screen == 3
    tool.on_key(ctx, "RIGHT")
    assert tool._screen == 0
    tool.deinit(ctx)


def test_left_cycles_screens_backwards(ctx):
    tool = _tool()
    tool.init(ctx)
    tool.on_key(ctx, "LEFT")
    assert tool._screen == 3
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



def test_device_hostname_called_once_not_per_frame(ctx):
    """Regression: device_hostname() + QR were re-generated on every render() call (blocking I/O)."""
    from unittest.mock import patch
    tool = _tool()
    tool.init(ctx)
    tool._screen = 3  # Install screen is now index 3
    img = Image.new("RGB", (320, 170))
    draw = ImageDraw.Draw(img)
    call_count = []
    with patch("flint.web.codegotchi.device_hostname", side_effect=lambda: call_count.append(1) or "myhost"):
        for _ in range(3):
            tool.render(draw, img)
    assert len(call_count) == 1, f"device_hostname() called {len(call_count)} times across 3 frames; expected 1"
    tool.deinit(ctx)


def test_tcp_error_visible_on_status_screen(ctx):
    """Regression: TCP errors were stored in _error but never shown on screen."""
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    from flint.display.config import ScaledDraw
    tool = _tool()
    tool.init(ctx)
    tool._screen = 0
    CODEGOTCHI_RUNTIME._error = "Address already in use"
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    # Some pixel in the content area below the header must be non-black to show the error.
    # We check a wide band below the header (y=20..60) where the error text should appear.
    # BG_PRIMARY is (13,13,26); error text is ERROR=(255,59,92).
    # Look for pixels with high red channel (error color) in the status content area.
    content_pixels = [img.getpixel((x, y)) for y in range(20, 80) for x in range(120, 320)]
    red_pixels = [p for p in content_pixels if p[0] > 200 and p[1] < 100]
    CODEGOTCHI_RUNTIME._error = None
    assert red_pixels, "TCP error text not rendered in red — _error is set but never displayed"
    tool.deinit(ctx)


def test_install_url_uses_web_runtime_port(ctx):
    """Regression: install URL had port hardcoded to 8080 regardless of FLINT_WEB_PORT."""
    from unittest.mock import patch
    from flint.web.runtime import RUNTIME as WEB_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._screen = 3  # Install screen is now index 3
    # Reset cached URL so it re-derives in this test
    tool._install_url = ""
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
    with patch("flint.web.codegotchi.device_hostname", return_value="myhost"):
        tool.render(draw, img)
    WEB_RUNTIME.port = original_port
    assert urls, "URL not captured"
    assert ":9090/" in urls[0], f"Expected port 9090 in URL, got: {urls[0]}"
    assert "myhost.local" in urls[0], f"Expected hostname in URL, got: {urls[0]}"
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
    # to isolate the right-side screen label from "CodeGotchi" on the left.
    header_pixels = [img.getpixel((x, 8)) for x in range(200, 316)]
    non_black = [p for p in header_pixels if any(c > 30 for c in p)]
    assert non_black, "Screen label not visible — likely drawn off-screen at x=w-4 (left-anchor)"
    tool.deinit(ctx)


def test_approval_overlay_renders_when_pending(ctx):
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    from flint.display.config import ScaledDraw
    tool = _tool()
    tool.init(ctx)
    CODEGOTCHI_RUNTIME._approval_pending = True
    CODEGOTCHI_RUNTIME._approval_context = "Edit: main.py"
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    CODEGOTCHI_RUNTIME._approval_pending = False
    CODEGOTCHI_RUNTIME._approval_context = ""
    centre_pixels = [img.getpixel((x, y)) for y in range(20, 100) for x in range(80, 280)]
    assert any(any(c > 30 for c in p) for p in centre_pixels), "Approval overlay rendered nothing"
    tool.deinit(ctx)


def test_ok_key_calls_respond_approval_true(ctx):
    from unittest.mock import patch
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CODEGOTCHI_RUNTIME._approval_pending = True
    CODEGOTCHI_RUNTIME._approval_context = "Edit: main.py"
    with patch.object(CODEGOTCHI_RUNTIME, "respond_approval") as mock_respond:
        result = tool.on_key(ctx, "OK")
        mock_respond.assert_called_once_with(True)
    assert result is None, "on_key must not exit during approval"
    CODEGOTCHI_RUNTIME._approval_pending = False
    CODEGOTCHI_RUNTIME._approval_context = ""
    tool.deinit(ctx)


def test_right_then_ok_during_approval_denies(ctx):
    """Modal: RIGHT moves focus to NO button, then OK confirms denial."""
    from unittest.mock import patch
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CODEGOTCHI_RUNTIME._approval_pending = True
    CODEGOTCHI_RUNTIME._approval_context = "Edit: main.py"
    with patch.object(CODEGOTCHI_RUNTIME, "respond_approval") as mock_respond:
        tool.on_key(ctx, "RIGHT")   # move focus to NO
        result = tool.on_key(ctx, "OK")
        mock_respond.assert_called_once_with(False)
    assert result is None, "on_key must not exit during approval"
    CODEGOTCHI_RUNTIME._approval_pending = False
    CODEGOTCHI_RUNTIME._approval_context = ""
    tool.deinit(ctx)


def test_back_key_during_approval_denies(ctx):
    """Modal: BACK cancels (deny) the approval request."""
    from unittest.mock import patch
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CODEGOTCHI_RUNTIME._approval_pending = True
    CODEGOTCHI_RUNTIME._approval_context = "Edit: main.py"
    with patch.object(CODEGOTCHI_RUNTIME, "respond_approval") as mock_respond:
        result = tool.on_key(ctx, "BACK")
        mock_respond.assert_called_once_with(False)
    assert result is None, "BACK during approval must deny, not exit"
    CODEGOTCHI_RUNTIME._approval_pending = False
    CODEGOTCHI_RUNTIME._approval_context = ""
    tool.deinit(ctx)


def test_approval_modal_resets_after_response(ctx):
    """After responding, modal is gone so the next BACK exits the tool."""
    from unittest.mock import patch
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CODEGOTCHI_RUNTIME._approval_pending = True
    CODEGOTCHI_RUNTIME._approval_context = "Edit: main.py"
    with patch.object(CODEGOTCHI_RUNTIME, "respond_approval"):
        tool.on_key(ctx, "OK")
    # approval_pending now False — simulate runtime clearing it
    CODEGOTCHI_RUNTIME._approval_pending = False
    CODEGOTCHI_RUNTIME._approval_context = ""
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK", "BACK after approval resolved must exit the tool"
    tool.deinit(ctx)


def test_back_key_outside_approval_exits(ctx):
    tool = _tool()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_deinit_resets_cached_install_url_and_qr():
    tool = _tool()
    tool._install_url = "http://myhost.local:8080/codegotchi/install.sh"
    tool._qr_img = object()  # sentinel — any non-None value
    tool.deinit(FlintContext(hal=get_hal()))
    assert tool._install_url == "", "deinit() must reset _install_url to '' so re-entry regenerates the URL"
    assert tool._qr_img is None, "deinit() must reset _qr_img to None so QR is regenerated on re-entry"


def test_install_sh_contains_permission_hook():
    from flint.web.codegotchi import install_sh
    content = install_sh("10.0.0.1").decode()
    assert "permission-hook.py" in content, "install.sh must write the permission hook script"
    assert "PermissionRequest" in content, "install.sh must register a PermissionRequest hook"
    assert "7802" in content, "permission hook must connect to approval port 7802"


def _extract_heredoc(content: str, heredoc_start_marker: str, end_token: str) -> str:
    """Extract the body of a bash heredoc between its opening marker and standalone closing token."""
    import re
    start = content.index(heredoc_start_marker)
    m = re.search(r"^" + re.escape(end_token) + r"$", content[start:], re.MULTILINE)
    assert m, f"Closing token {end_token!r} not found after {heredoc_start_marker!r}"
    return content[start : start + m.end()]


def test_permission_hook_outputs_hookspecificoutput_format():
    """BUG: permission-hook.py printed {"decision":"approve"} but CC expects hookSpecificOutput format."""
    from flint.web.codegotchi import install_sh
    content = install_sh("10.0.0.1").decode()
    hook_block = _extract_heredoc(content, 'cat > "$HOOK_DIR/permission-hook.py"', "PYHOOKEOF")
    assert "hookSpecificOutput" in hook_block, (
        "permission-hook.py must output hookSpecificOutput wrapper — "
        "Claude Code PermissionRequest hook requires this exact shape"
    )
    assert '"behavior"' in hook_block, (
        'permission-hook.py must use decision.behavior field — '
        'expected {"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow/deny"}}}'
    )
    assert '"allow"' in hook_block, "permission-hook.py must output behavior=allow for APPROVE"
    assert '"deny"' in hook_block, "permission-hook.py must output behavior=deny for DENY"
    assert '"hookEventName"' in hook_block, "permission-hook.py must include hookEventName in hookSpecificOutput"


def test_install_sh_contains_opencode_plugin():
    from flint.web.codegotchi import install_sh
    content = install_sh("10.0.0.1").decode()
    assert "opencode-plugin.js" in content, "install.sh must write the OpenCode plugin"
    assert "tool.execute.before" in content, "plugin must hook tool.execute.before"
    assert "session.deleted" in content, "plugin must hook session.deleted"
    assert "plugins/codegotchi" in content, "plugin must be symlinked into OpenCode plugins dir"


def test_opencode_plugin_uses_correct_permission_hook_name_and_contract():
    """BUG: plugin used 'permission.asked' (wrong name) and returned value (wrong contract).
    Correct: 'permission.ask' with output mutation: output.status = 'allow'|'deny'.
    """
    from flint.web.codegotchi import install_sh
    content = install_sh("10.0.0.1").decode()
    plugin_block = _extract_heredoc(content, 'cat > "$HOOK_DIR/opencode-plugin.js"', "OPENCODEEOF")
    assert '"permission.ask"' in plugin_block, (
        "OpenCode plugin must use 'permission.ask' hook name — "
        "'permission.asked' does not exist in @opencode/plugin SDK"
    )
    assert "permission.asked" not in plugin_block, (
        "OpenCode plugin must NOT use 'permission.asked' — correct name is 'permission.ask'"
    )
    assert "output.status" in plugin_block, (
        "OpenCode permission.ask must set output.status — "
        "decisions are communicated via mutation, not return value"
    )


def test_resolve_state_approval_takes_priority(ctx):
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    CODEGOTCHI_RUNTIME._approval_pending = True
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._approval_pending = False
    tool.deinit(ctx)
    assert state == "approval"


def test_resolve_state_working_on_new_tool(ctx):
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "old_tool"
    tool._last_tool_time = time.monotonic()
    CODEGOTCHI_RUNTIME._last_tool = "new_tool"
    CODEGOTCHI_RUNTIME._running = True
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._last_tool = ""
    CODEGOTCHI_RUNTIME._running = False
    tool.deinit(ctx)
    assert state == "working"


def test_resolve_state_thinking_after_3s(ctx):
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "some_tool"
    tool._last_tool_time = time.monotonic() - 4.0
    CODEGOTCHI_RUNTIME._last_tool = "some_tool"
    CODEGOTCHI_RUNTIME._running = True
    CODEGOTCHI_RUNTIME._status = "thinking"
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._last_tool = ""
    CODEGOTCHI_RUNTIME._running = False
    CODEGOTCHI_RUNTIME._status = "idle"
    tool.deinit(ctx)
    assert state == "thinking"


def test_resolve_state_happy_on_tier_up(ctx):
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    from unittest.mock import PropertyMock, patch
    tool = _tool()
    tool.init(ctx)
    tool._prev_tier = 0
    with patch.object(type(CODEGOTCHI_RUNTIME), "tier", new_callable=PropertyMock, return_value=1):
        state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    tool.deinit(ctx)
    assert state == "happy"


def test_resolve_state_idle_default(ctx):
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_time = time.monotonic() - 4.0
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    tool.deinit(ctx)
    assert state == "idle"


def test_resolve_state_thinking_when_last_tool_never_clears(ctx):
    """BUG: rt.last_tool is never cleared by runtime; thinking must still be reachable."""
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    # Simulate: tool was used, time has passed, but runtime still holds the last tool name
    tool._last_tool_seen = "bash"
    tool._last_tool_time = time.monotonic() - 4.0
    CODEGOTCHI_RUNTIME._last_tool = "bash"  # runtime never clears this
    CODEGOTCHI_RUNTIME._running = True
    CODEGOTCHI_RUNTIME._status = "thinking"
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._last_tool = ""
    CODEGOTCHI_RUNTIME._running = False
    CODEGOTCHI_RUNTIME._status = "idle"
    tool.deinit(ctx)
    assert state == "thinking", f"got '{state}' — thinking unreachable when last_tool persists"


def test_resolve_state_no_thinking_before_any_tool_used(ctx):
    """BUG: _last_tool_time=0.0 causes thinking to fire immediately on connect."""
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    # Fresh tool: _last_tool_time is 0.0, no tool ever used in this session
    CODEGOTCHI_RUNTIME._last_tool = ""
    CODEGOTCHI_RUNTIME._running = True
    CODEGOTCHI_RUNTIME._status = "connected"
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._running = False
    CODEGOTCHI_RUNTIME._status = "idle"
    tool.deinit(ctx)
    assert state != "thinking", "got 'thinking' before any tool was ever used"


def test_resolve_state_thinking_uses_rt_status(ctx):
    """GAP: _resolve_state must use rt.status to detect thinking, not only local timer."""
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    tool._last_tool_seen = "bash"
    tool._last_tool_time = time.monotonic() - 4.0
    CODEGOTCHI_RUNTIME._last_tool = "bash"
    CODEGOTCHI_RUNTIME._running = True
    CODEGOTCHI_RUNTIME._status = "thinking"
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._last_tool = ""
    CODEGOTCHI_RUNTIME._running = False
    CODEGOTCHI_RUNTIME._status = "idle"
    tool.deinit(ctx)
    assert state == "thinking"


def test_resolve_state_thinking_wins_over_working_within_3s(ctx):
    """BUG: thinking is eclipsed by working when rt.status==thinking but last_tool_time < 3s."""
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    tool = _tool()
    tool.init(ctx)
    # Tool was seen just now (within the 3s "recently_active" window) but Claude is still thinking
    tool._last_tool_seen = "bash"
    tool._last_tool_time = time.monotonic() - 0.5
    CODEGOTCHI_RUNTIME._last_tool = "bash"
    CODEGOTCHI_RUNTIME._running = True
    CODEGOTCHI_RUNTIME._status = "thinking"
    state = tool._resolve_state(CODEGOTCHI_RUNTIME)
    CODEGOTCHI_RUNTIME._last_tool = ""
    CODEGOTCHI_RUNTIME._running = False
    CODEGOTCHI_RUNTIME._status = "idle"
    tool.deinit(ctx)
    assert state == "thinking", f"got '{state}' — thinking eclipsed by working within 3s window"
