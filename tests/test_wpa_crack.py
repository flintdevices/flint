import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import unittest.mock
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


def test_results_ignores_unbound_keys_without_replacing_status(tool):
    tool._phase = "results"
    tool._status = "Not found"

    tool._on_key_results(None, "UP")

    assert tool._status == "Not found"


def test_analysis_error_status_translates_prefix_and_preserves_detail(
    tool, use_language, monkeypatch
):
    use_language("pt_BR", {"Error: {error}": "Erro: {error}"})
    tool._phase = "analyzing"
    tool._target_path = "capture.cap"

    def fail_list_networks(_path):
        raise RuntimeError("arquivo ilegível")

    monkeypatch.setattr(tool, "_list_networks", fail_list_networks)
    tool._analyze_worker()

    assert tool._display_status(tool._status) == "Erro: arquivo ilegível"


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
# Loot path (ADR-0034: canonical ~/.flint root)
# ---------------------------------------------------------------------------

def test_loot_path_is_under_canonical_flint_loot_dir():
    from flint.core.paths import flint_home
    from tools.wifi.wpa_crack import _LOOT_DIR
    assert str(_LOOT_DIR).startswith(str(flint_home() / "loot"))


def test_handshake_dirs_are_under_canonical_flint_loot_or_pwnagotchi():
    from flint.core.paths import flint_home
    from tools.wifi.wpa_crack import _HANDSHAKE_DIRS
    assert isinstance(_HANDSHAKE_DIRS, list)
    assert len(_HANDSHAKE_DIRS) > 0
    flint_loot = str(flint_home() / "loot")
    for d in _HANDSHAKE_DIRS:
        # Pwnagotchi's own handshake dir is a different application's data,
        # not flint's, so it is deliberately left outside flint_home().
        assert str(d).startswith(flint_loot) or str(d).startswith("/root/loot/Pwnagotchi")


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


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"target", "wordlist", "bssid"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_start_crack") as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_start.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_requires_target_and_wordlist(tool, ctx, monkeypatch):
    monkeypatch.setattr(tool, "_scan_targets", lambda: [])
    monkeypatch.setattr(tool, "_find_wordlists", lambda: [])
    events = []
    with unittest.mock.patch.object(tool, "_start_crack") as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: True)
    mock_start.assert_not_called()
    assert any("no handshake target or wordlist" in e["text"] for e in events if e["type"] == "line")
    assert not any(e["type"] == "result" for e in events)


def test_cli_run_starts_crack_with_provided_args(tool, ctx, monkeypatch):
    monkeypatch.setattr(tool, "_scan_targets", lambda: [])
    monkeypatch.setattr(tool, "_find_wordlists", lambda: [])

    def fake_start_crack() -> None:
        tool._running = True
        tool._status = "Cracking..."

    events = []
    with unittest.mock.patch.object(tool, "_start_crack", side_effect=fake_start_crack):
        tool.cli_run(
            ctx,
            {"target": "/tmp/hs.cap", "wordlist": "/tmp/wl.txt", "bssid": "AA:BB:CC:DD:EE:FF"},
            events.append,
            lambda: True,
        )

    assert tool._target_path == "/tmp/hs.cap"
    assert tool._wordlist_path == "/tmp/wl.txt"
    assert tool._bssid == "AA:BB:CC:DD:EE:FF"
    assert any(e["type"] == "result" for e in events)


def test_cli_run_reports_cracked_key(tool, ctx, monkeypatch):
    monkeypatch.setattr(tool, "_scan_targets", lambda: [])
    monkeypatch.setattr(tool, "_find_wordlists", lambda: [])
    monkeypatch.setattr("time.sleep", lambda s: None)

    def fake_start_crack() -> None:
        tool._running = True
        tool._status = "Cracking..."
        tool._found_key = "hunter2"
        tool._keys_tested = 500

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1

    events = []
    with unittest.mock.patch.object(tool, "_start_crack", side_effect=fake_start_crack):
        tool.cli_run(
            ctx,
            {"target": "/tmp/hs.cap", "wordlist": "/tmp/wl.txt"},
            events.append,
            should_stop,
        )

    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["found_key"] == "hunter2"
    assert result["data"]["keys_tested"] == 500
