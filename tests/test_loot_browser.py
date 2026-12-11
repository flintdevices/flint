import json
import os
import struct
import time

os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme

from tools.system import loot_browser
from tools.system.loot_browser import LootBrowserTool, LootDetailScreen


def _make_ctx():
    return FlintContext(hal=get_hal())


def _render(screen, ctx=None):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())
    return img


def test_tool_has_required_attributes():
    t = LootBrowserTool()
    assert t.id == "loot_browser"
    assert t.name == "Loot Browser"
    assert t.category == "System"
    assert t.help_text


def test_init_returns_under_16ms(tmp_path, monkeypatch):
    monkeypatch.setattr(loot_browser, "_LOOT_DIR", tmp_path / "loot")
    t = LootBrowserTool()
    ctx = _make_ctx()
    start = time.monotonic()
    t.init(ctx)
    elapsed_ms = (time.monotonic() - start) * 1000
    assert elapsed_ms < 16, f"init() took {elapsed_ms:.2f}ms"


def test_init_roots_browser_at_loot_dir(tmp_path, monkeypatch):
    loot_dir = tmp_path / "loot"
    monkeypatch.setattr(loot_browser, "_LOOT_DIR", loot_dir)
    t = LootBrowserTool()
    ctx = _make_ctx()
    t.init(ctx)
    assert t._browser is not None
    assert t._browser.cwd == loot_dir
    assert loot_dir.is_dir()


def test_back_at_root_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr(loot_browser, "_LOOT_DIR", tmp_path / "loot")
    t = LootBrowserTool()
    ctx = _make_ctx()
    t.init(ctx)
    assert t.on_key(ctx, "BACK") == "BACK"


def test_select_pushes_loot_detail_screen(tmp_path, monkeypatch):
    loot_dir = tmp_path / "loot"
    monkeypatch.setattr(loot_browser, "_LOOT_DIR", loot_dir)
    from pixie.nav_stack import NavStack

    t = LootBrowserTool()
    ctx = _make_ctx()
    ctx.nav = NavStack()
    t.init(ctx)
    f = loot_dir / "notes.txt"
    f.write_text("hello\nworld\n")
    t._browser.refresh()
    t._open_detail(f)
    assert ctx.nav is not None
    pushed = ctx.nav.pop()
    assert isinstance(pushed, LootDetailScreen)
    assert pushed.module_name == "notes.txt"


def test_render_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(loot_browser, "_LOOT_DIR", tmp_path / "loot")
    t = LootBrowserTool()
    ctx = _make_ctx()
    t.init(ctx)
    _render(t)


# --- LootDetailScreen: one fixture file per supported extension ---

def _make_pcap(tmp_path, link_type=1):
    header = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, link_type)
    eth = b"\xff" * 6 + b"\x00" * 6 + b"\x08\x00" + b"\x00" * 20
    rec = struct.pack("<IIII", 0, 0, len(eth), len(eth)) + eth
    path = tmp_path / "capture.pcap"
    path.write_bytes(header + rec)
    return path


def _make_hccapx(tmp_path):
    essid = b"TestNet"
    data = b"HCPX" + b"\x00" * 4 + b"\x00" + bytes([len(essid)]) + essid.ljust(32, b"\x00")
    assert len(data) == 42
    data += b"\x00" * 17  # keyver(1) + keymic(16) -> offset 59
    data += bytes(range(6))  # mac_ap (6 bytes) at offset 59..65
    path = tmp_path / "handshake.hccapx"
    path.write_bytes(data)
    return path


def _make_cap(tmp_path):
    # Same libpcap container as .pcap but with no parseable 802.11 beacon --
    # exercises the "Unknown" fallback path of _extract_beacon.
    header = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 105)
    frame = b"\x08\x00" + b"\x00" * 22  # too short to be a valid beacon body
    rec = struct.pack("<IIII", 0, 0, len(frame), len(frame)) + frame
    path = tmp_path / "wifi.cap"
    path.write_bytes(header + rec)
    return path


def _make_sub(tmp_path):
    text = (
        "Filetype: Flipper SubGhz RAW File\n"
        "Version: 1\n"
        "Frequency: 433920000\n"
        "Preset: FuriHalSubGhzPresetOok650Async\n"
        "Protocol: RAW\n"
        "RAW_Data: 100 -100 200 -200\n"
    )
    path = tmp_path / "signal.sub"
    path.write_text(text)
    return path


def _make_nfc(tmp_path):
    text = (
        "Filetype: Flipper NFC device\n"
        "Version: 4\n"
        "Device type: NTAG/Ultralight\n"
        "UID: 04 11 22 33 44 55 66\n"
        "ATQA: 00 44\n"
        "SAK: 00\n"
    )
    path = tmp_path / "tag.nfc"
    path.write_text(text)
    return path


def _make_json(tmp_path):
    path = tmp_path / "card.json"
    path.write_text(json.dumps({"uid": "AA:BB:CC", "type": "Mifare Classic"}))
    return path


def _make_txt(tmp_path):
    path = tmp_path / "run.log"
    path.write_text("line one\nline two\n")
    return path


def _make_other(tmp_path):
    path = tmp_path / "blob.bin"
    path.write_bytes(bytes(range(32)))
    return path


def test_loot_detail_renders_for_every_supported_extension(tmp_path):
    makers = [
        _make_pcap,
        _make_hccapx,
        _make_cap,
        _make_sub,
        _make_nfc,
        _make_json,
        _make_txt,
        _make_other,
    ]
    for make in makers:
        path = make(tmp_path)
        screen = LootDetailScreen(path)
        assert screen.module_name == path.name
        _render(screen)  # must not raise
        assert screen.on_key("BACK") == "BACK"


def test_loot_detail_nfc_extracts_uid(tmp_path):
    path = _make_nfc(tmp_path)
    screen = LootDetailScreen(path)
    assert screen._error is None
    values = [c.value for c in screen._cards]
    assert any("04" in (v or "") for v in values)


def test_loot_detail_sub_extracts_frequency(tmp_path):
    path = _make_sub(tmp_path)
    screen = LootDetailScreen(path)
    assert screen._error is None
    values = [c.value for c in screen._cards]
    assert any("433.920" in (v or "") for v in values)


def test_loot_detail_text_uses_output_screen(tmp_path):
    path = _make_txt(tmp_path)
    screen = LootDetailScreen(path)
    assert screen._output is not None
    assert "line one" in screen._output.lines
