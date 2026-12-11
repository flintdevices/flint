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
    from tools.net.packet_sniffer import PacketSnifferTool
    return PacketSnifferTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("packet_sniffer")
    assert t is not None
    assert t.name
    assert t.category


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


def test_deinit_idempotent_without_init(tool, ctx):
    # deinit must be safe even if init() never ran (or failed partially).
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise_with_empty_capture(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_log_view_empty_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "RIGHT")  # Stats -> Log, no packets captured yet
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_default_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, None)
    tool.deinit(ctx)


def test_render_with_packets_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._log.append({"time": "12:00:00", "proto": "TCP", "src": "10.0.0.1",
                       "dst": "10.0.0.2", "len": 128})
    tool._stats["packets"] = 1
    tool._stats["bytes"] = 128
    tool._stats["proto_counts"]["TCP"] += 1
    tool._stats["src_counts"]["10.0.0.1"] += 1
    tool._stats["dst_counts"]["10.0.0.2"] += 1
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # Stats view
    tool.on_key(ctx, "RIGHT")
    tool.render(draw, img)  # Log view
    tool.deinit(ctx)


def test_slot_actions_are_clear_and_save(tool):
    assert [label for label, _ in tool._slot_actions()] == ["Clear", "Save"]


def test_key1_clears_stats_and_log(tool, ctx):
    tool.init(ctx)
    tool._log.append({"time": "12:00:00", "proto": "TCP", "src": "10.0.0.1",
                       "dst": "10.0.0.2", "len": 128})
    tool._stats["packets"] = 1
    tool.on_key(ctx, "KEY1")
    assert len(tool._log) == 0
    assert tool._stats["packets"] == 0
    tool.deinit(ctx)


def test_key2_save_with_no_packets_sets_status(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY2")
    assert "No packets" in tool._status_msg
    tool.deinit(ctx)


def test_save_pcap_uses_loot_dir_convention(tool, ctx, monkeypatch, tmp_path):
    """PCAP save must land under the canonical loot directory (ADR-0034):
    ~/.flint/loot/PacketSniffer — there is no ctx.hal.storage_path() HAL
    method for arbitrary file writes."""
    import scapy.utils as scapy_utils
    from tools.net import packet_sniffer

    monkeypatch.setattr(packet_sniffer, "_LOOT_DIR", tmp_path / "loot" / "PacketSniffer")
    captured = {}

    def fake_wrpcap(path, pkts):
        captured["path"] = path
        captured["pkts"] = pkts

    monkeypatch.setattr(scapy_utils, "wrpcap", fake_wrpcap)

    tool.init(ctx)
    tool._packets.append(b"dummy-packet")
    tool.on_key(ctx, "KEY2")

    deadline = time.monotonic() + 2.0
    while "path" not in captured and time.monotonic() < deadline:
        time.sleep(0.01)

    assert "path" in captured, "wrpcap was never called"
    assert "loot" in captured["path"]
    assert "PacketSniffer" in captured["path"]
    assert captured["path"].endswith(".pcap")
    tool.deinit(ctx)


def test_left_right_switches_view(tool, ctx):
    tool.init(ctx)
    assert tool._view_idx == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._view_idx == 1
    tool.on_key(ctx, "LEFT")
    assert tool._view_idx == 0
    tool.deinit(ctx)


def test_on_key_back_stops_capture_and_exits(tool, ctx):
    tool.init(ctx)
    tool._capturing = True
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    assert tool._capturing is False
    tool.deinit(ctx)


def test_classify_arp_packet(tool):
    class FakeARP:
        psrc = "10.0.0.1"
        pdst = "10.0.0.2"

    class FakePkt:
        def haslayer(self, layer):
            return layer is FakeARP

        def __getitem__(self, layer):
            return FakeARP()

    tool._scapy_layers = {"ARP": FakeARP, "IP": None, "TCP": None,
                           "UDP": None, "ICMP": None, "DNS": None}
    proto, src, dst = tool._classify(FakePkt())
    assert proto == "ARP"
    assert src == "10.0.0.1"
    assert dst == "10.0.0.2"


def test_bytes_per_sec_empty_is_zero(tool):
    assert tool._bytes_per_sec([]) == 0.0


def test_bytes_per_sec_computes_rate(tool):
    now = time.time()
    samples = [(now - 1.0, 100), (now - 0.5, 100)]
    rate = tool._bytes_per_sec(samples)
    assert rate > 0
