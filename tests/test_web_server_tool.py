from __future__ import annotations

import os

os.environ["FLINT_MOCK_HAL"] = "1"

import unittest.mock  # noqa: E402

import pytest  # noqa: E402
from PIL import Image  # noqa: E402

from flint.hal.factory import get_hal  # noqa: E402
from flint.web.auth import AuthManager  # noqa: E402
from flint.web.runtime import RUNTIME  # noqa: E402
from pixie.keys import KEY1, KEY2  # noqa: E402
from pixie.widgets.text_input import TextInput  # noqa: E402
from tools.system.web_server_tool import (  # noqa: E402
    WebServerTool,
    _FOCUS_AUTO,
    _FOCUS_PORT,
)

_GLOBE = chr(0xF0AC)


# ---------------------------------------------------------------------------
# Stubs / fixtures
# ---------------------------------------------------------------------------

class _Ctx:
    def __init__(self, hal):
        self.hal = hal
        self.screen_cast = None
        self.remote_input = None
        self.status_icons: list = []

    @property
    def capabilities(self):
        return self.hal.capabilities()


class _FakeLoop:
    """Stand-in for an asyncio loop owned by a server thread."""
    def __init__(self) -> None:
        self.stop_requested = False

    def stop(self) -> None:
        self.stop_requested = True

    def call_soon_threadsafe(self, fn, *args) -> None:
        fn(*args)


@pytest.fixture(autouse=True)
def _reset_runtime():
    """RUNTIME is a process-wide singleton — isolate every test."""
    def _clear():
        RUNTIME._loop = None
        RUNTIME._running = False
        RUNTIME.ip = ""
        RUNTIME.port = 0
        RUNTIME._status_icons = None
    _clear()
    yield
    _clear()


def _make_tool(hal=None):
    hal = hal or get_hal()
    ctx = _Ctx(hal)
    tool = WebServerTool()
    tool.init(ctx)
    return tool, ctx


def _draw():
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    return ScaledDraw(img), img


def _theme():
    from flint.display.theme import THEME
    return THEME


# ---------------------------------------------------------------------------
# init() reflects persisted storage (form must never contradict storage)
# ---------------------------------------------------------------------------

def test_init_empty_when_unconfigured():
    tool, _ = _make_tool()
    assert tool._inp_user.value == ""
    assert tool._sel_auto.value == "OFF"


def test_init_prefills_username_and_autostart_from_storage():
    hal = get_hal()
    AuthManager(hal).set_credential("admin", "secret")
    hal.storage_set(None, "web_server", "autostart", "1")

    tool, _ = _make_tool(hal)
    assert tool._inp_user.value == "admin"
    assert tool._sel_auto.value == "ON"
    assert tool._auth.is_configured() is True


# ---------------------------------------------------------------------------
# Credential save flow
# ---------------------------------------------------------------------------

def test_save_requires_user_and_pass():
    tool, ctx = _make_tool()
    tool.on_key(ctx, KEY1)
    assert tool._save_msg == "USER + PASS REQUIRED"
    assert tool._auth.is_configured() is False


def test_save_persists_credentials():
    tool, ctx = _make_tool()
    tool._inp_user.value = "root"
    tool._inp_pass.value = "hunter2"
    tool.on_key(ctx, KEY1)

    assert tool._save_msg == "SAVED"
    assert tool._auth.is_configured() is True
    assert ctx.hal.storage_get(None, "web_server", "username") == "root"


# ---------------------------------------------------------------------------
# Autostart toggle persists immediately
# ---------------------------------------------------------------------------

def test_autostart_toggle_persists():
    tool, ctx = _make_tool()
    tool._focus.select(_FOCUS_AUTO)

    tool.on_key(ctx, "RIGHT")
    assert tool._sel_auto.value == "ON"
    assert ctx.hal.storage_get(None, "web_server", "autostart") == "1"

    tool.on_key(ctx, "LEFT")
    assert tool._sel_auto.value == "OFF"
    assert ctx.hal.storage_get(None, "web_server", "autostart") == "0"


def test_translated_autostart_values_still_persist(monkeypatch):
    from tools.system import web_server_tool

    translations = {"OFF": "DESLIGADO", "ON": "LIGADO"}
    monkeypatch.setattr(
        web_server_tool,
        "tr",
        lambda msgid: translations.get(msgid, msgid),
        raising=False,
    )
    hal = get_hal()
    hal.storage_set(None, "web_server", "autostart", "0")
    try:
        tool, ctx = _make_tool(hal)
        assert tool._sel_auto.choices == ["DESLIGADO", "LIGADO"]
        tool._focus.select(_FOCUS_AUTO)
        tool.on_key(ctx, "RIGHT")

        assert tool._sel_auto.value == "LIGADO"
        assert ctx.hal.storage_get(None, "web_server", "autostart") == "1"
    finally:
        hal.storage_set(None, "web_server", "autostart", "0")


# ---------------------------------------------------------------------------
# Port field: prefilled, validated, persisted, used to bind
# ---------------------------------------------------------------------------

def test_port_defaults_to_web_port():
    from flint.config import WEB_PORT
    tool, _ = _make_tool()
    assert tool._inp_port.value == str(WEB_PORT)


def test_port_prefilled_from_storage():
    hal = get_hal()
    hal.storage_set(None, "web_server", "port", "9000")
    tool, _ = _make_tool(hal)
    assert tool._inp_port.value == "9000"


def test_valid_port_persists_after_edit():
    tool, ctx = _make_tool()
    tool._focus.select(_FOCUS_PORT)
    tool._inp_port.value = "9090"  # as set by the text-entry callback
    tool.on_key(ctx, "DOWN")
    assert ctx.hal.storage_get(None, "web_server", "port") == "9090"
    assert tool._save_msg == "PORT SAVED"


@pytest.mark.parametrize("bad", ["0", "65536", "abc", "", "-1", "80 80"])
def test_invalid_port_is_rejected_and_reverted(bad):
    from flint.config import WEB_PORT
    tool, ctx = _make_tool()
    tool._focus.select(_FOCUS_PORT)
    tool._inp_port.value = bad
    tool.on_key(ctx, "DOWN")
    assert ctx.hal.storage_get(None, "web_server", "port") in (None, "")
    assert tool._inp_port.value == str(WEB_PORT)
    assert tool._save_msg == "PORT: 1-65535"


def test_port_not_committed_while_editing():
    tool, ctx = _make_tool()
    tool._focus.select(_FOCUS_PORT)
    tool.on_key(ctx, "9")  # starts the inline editor on a keyboard device
    assert tool._inp_port.is_editing()
    assert ctx.hal.storage_get(None, "web_server", "port") in (None, "")


def test_server_binds_configured_port():
    from flint.web.runtime import configured_port
    hal = get_hal()
    hal.storage_set(None, "web_server", "port", "9123")
    assert configured_port(hal) == 9123


def test_configured_port_falls_back_on_garbage():
    from flint.config import WEB_PORT
    from flint.web.runtime import configured_port
    hal = get_hal()
    hal.storage_set(None, "web_server", "port", "nope")
    assert configured_port(hal) == WEB_PORT
    assert configured_port(None) == WEB_PORT


# ---------------------------------------------------------------------------
# Save/Start are action-bar slots (ADR-0022), reachable regardless of focus
# ---------------------------------------------------------------------------

def test_key1_saves_regardless_of_focus():
    tool, ctx = _make_tool()
    tool._inp_user.value = "root"
    tool._inp_pass.value = "hunter2"
    tool._focus.select(_FOCUS_PORT)

    tool.on_key(ctx, KEY1)
    assert tool._save_msg == "SAVED"


def test_key2_starts_server():
    tool, ctx = _make_tool()
    with unittest.mock.patch.object(tool, "_start_server") as mock_start:
        tool.on_key(ctx, KEY2)
    mock_start.assert_called_once()


# ---------------------------------------------------------------------------
# Shared runtime: tool reflects an autostart-started server it did not launch
# ---------------------------------------------------------------------------

def test_running_state_comes_from_shared_runtime():
    tool, ctx = _make_tool()
    assert RUNTIME.running is False

    RUNTIME.bind_status_icons(ctx.status_icons)
    RUNTIME.mark_running(_FakeLoop(), "192.168.0.42", 8080)

    # Globe icon appears, render takes the RUNNING branch without error.
    assert _GLOBE in ctx.status_icons
    draw, img = _draw()
    tool.render(draw, img, theme=_theme())  # must not raise

    RUNTIME.mark_stopped()
    assert _GLOBE not in ctx.status_icons


def test_ok_stops_shared_server_when_running():
    tool, ctx = _make_tool()
    loop = _FakeLoop()
    RUNTIME.bind_status_icons(ctx.status_icons)
    RUNTIME.mark_running(loop, "10.0.0.1", 8080)

    tool.on_key(ctx, "OK")
    assert loop.stop_requested is True


def test_start_refused_while_running():
    tool, ctx = _make_tool()
    RUNTIME.mark_running(_FakeLoop(), "10.0.0.1", 8080)

    # _start_server is the guard; the running screen intercepts OK before this,
    # but the guard must still hold if reached (startup race).
    tool._start_server()
    assert tool._save_msg == "ALREADY RUNNING"


# ---------------------------------------------------------------------------
# BACK exits
# ---------------------------------------------------------------------------

def test_back_returns_back():
    tool, ctx = _make_tool()
    assert tool.on_key(ctx, "BACK") == "BACK"


# ---------------------------------------------------------------------------
# Password masking does not mutate the stored value, and actually masks
# ---------------------------------------------------------------------------

def test_render_does_not_mutate_password_value():
    tool, ctx = _make_tool()
    tool._inp_pass.value = "hunter2"
    draw, img = _draw()
    tool.render(draw, img, theme=_theme())
    assert tool._inp_pass.value == "hunter2"


def _render_input(field: TextInput) -> list:
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    field.render(ScaledDraw(img), img, rect=(0, 0, 304, 18), focused=False)
    return list(img.get_flattened_data())


def test_masked_input_draws_asterisks_not_value():
    masked = _render_input(TextInput(label="PASSWORD", value="secret", mask=True))
    as_stars = _render_input(TextInput(label="PASSWORD", value="******", mask=False))
    cleartext = _render_input(TextInput(label="PASSWORD", value="secret", mask=False))

    assert masked == as_stars       # masked field renders asterisks
    assert masked != cleartext      # and not the real characters


# ---------------------------------------------------------------------------
# Placeholder shows only on an empty focused field, never overwriting a value
# ---------------------------------------------------------------------------

def test_placeholder_only_when_empty():
    empty_focused = _render_input_focused(TextInput(label="USERNAME", value=""))
    filled_focused = _render_input_focused(TextInput(label="USERNAME", value="admin"))
    # A filled field must not look like the empty placeholder state.
    assert empty_focused != filled_focused


def _render_input_focused(field: TextInput) -> list:
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    field.render(ScaledDraw(img), img, rect=(0, 0, 304, 18), focused=True, has_keyboard=True)
    return list(img.get_flattened_data())


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared():
    tool, _ = _make_tool()
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running():
    tool, ctx = _make_tool()
    RUNTIME.mark_running(_FakeLoop(), "10.0.0.1", 8080)

    events = []
    with unittest.mock.patch.object(tool, "_start_server") as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: False)

    mock_start.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_server_and_reports_running():
    tool, ctx = _make_tool()
    loop = _FakeLoop()

    def fake_start() -> None:
        RUNTIME.mark_running(loop, "10.0.0.5", 8080)

    events = []
    with unittest.mock.patch.object(tool, "_start_server", side_effect=fake_start) as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: True)

    mock_start.assert_called_once()
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("running at http://10.0.0.5:8080" in line for line in lines)
    assert loop.stop_requested is True

    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["ip"] == "10.0.0.5"
    assert result["data"]["port"] == 8080


def test_cli_run_reports_error():
    tool, ctx = _make_tool()

    def fake_start() -> None:
        tool._error_msg = "bind failed"

    events = []
    with unittest.mock.patch.object(tool, "_start_server", side_effect=fake_start):
        tool.cli_run(ctx, {}, events.append, lambda: True)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("bind failed" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["running"] is False
