import os
os.environ["FLINT_MOCK_HAL"] = "1"

import re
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
    from tools.wifi.wpa_crack import WpaCrack
    return WpaCrack()


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("wpa_crack")
    assert t is not None
    assert t.name
    assert t.category == "WiFi"


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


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


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_up_down_do_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------

def test_initial_phase_is_files(tool, ctx):
    tool.init(ctx)
    assert tool._phase == "files"
    tool.deinit(ctx)


def test_initial_selected_idx_is_zero(tool, ctx):
    tool.init(ctx)
    assert tool._selected_idx == 0
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# argv construction (no subprocess)
# ---------------------------------------------------------------------------

def test_build_aircrack_argv_cap_no_bssid():
    from tools.wifi.wpa_crack import WpaCrack
    t = WpaCrack()
    argv = t._build_crack_argv("/root/loot/Handshakes/hs_test.cap", "/usr/share/wordlists/rockyou.txt", bssid=None)
    assert argv[0] == "aircrack-ng"
    assert "-w" in argv
    wl_idx = argv.index("-w") + 1
    assert argv[wl_idx] == "/usr/share/wordlists/rockyou.txt"
    assert "/root/loot/Handshakes/hs_test.cap" in argv
    assert "-b" not in argv


def test_build_aircrack_argv_with_bssid():
    from tools.wifi.wpa_crack import WpaCrack
    t = WpaCrack()
    argv = t._build_crack_argv("/loot/hs.cap", "/wl.txt", bssid="AA:BB:CC:DD:EE:FF")
    assert "-b" in argv
    b_idx = argv.index("-b") + 1
    assert argv[b_idx] == "AA:BB:CC:DD:EE:FF"


def test_build_aircrack_argv_no_shell_injection():
    from tools.wifi.wpa_crack import WpaCrack
    t = WpaCrack()
    # argv must be a list of strings, never a shell string
    argv = t._build_crack_argv("/a.cap", "/w.txt", bssid=None)
    assert isinstance(argv, list)
    assert all(isinstance(a, str) for a in argv)


# ---------------------------------------------------------------------------
# Output parsing
# ---------------------------------------------------------------------------

def test_parse_aircrack_progress_line():
    from tools.wifi.wpa_crack import WpaCrack
    t = WpaCrack()
    line = "[00:01:23] 12345/67890 keys tested (2456.78 k/s)"
    keys, speed = t._parse_progress(line)
    assert keys == 12345
    assert "2456" in speed


def test_parse_aircrack_key_found_line():
    from tools.wifi.wpa_crack import WpaCrack
    t = WpaCrack()
    line = "KEY FOUND! [ mysecretpassword ]"
    key = t._parse_key_found(line)
    assert key == "mysecretpassword"


def test_parse_aircrack_key_found_returns_none_on_miss():
    from tools.wifi.wpa_crack import WpaCrack
    t = WpaCrack()
    key = t._parse_key_found("[00:01:23] 12345/67890 keys tested")
    assert key is None


# ---------------------------------------------------------------------------
# Loot path
# ---------------------------------------------------------------------------

def test_loot_path_is_under_root_loot():
    from tools.wifi.wpa_crack import _LOOT_DIR
    assert str(_LOOT_DIR).startswith("/root/loot")


def test_handshake_dir_is_under_root_loot():
    from tools.wifi.wpa_crack import _HANDSHAKE_DIRS
    assert isinstance(_HANDSHAKE_DIRS, list)
    assert len(_HANDSHAKE_DIRS) > 0
    for d in _HANDSHAKE_DIRS:
        assert str(d).startswith("/root/loot")


# ---------------------------------------------------------------------------
# Render phases (no crash in each phase)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("phase", ["files", "wordlist", "cracking", "results"])
def test_render_each_phase_does_not_raise(tool, ctx, phase):
    tool.init(ctx)
    tool._phase = phase
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
