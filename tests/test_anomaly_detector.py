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
    from tools.system.anomaly_detector import AnomalyDetectorTool
    return AnomalyDetectorTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("anomaly_detector")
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


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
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


def test_render_all_views(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    for _ in range(3):
        tool.render(draw, img, theme=Theme())
        tool.on_key(ctx, "RIGHT")
    tool.deinit(ctx)


def test_on_key_ok_toggles_monitoring(tool, ctx):
    tool.init(ctx)
    assert not tool._monitoring
    tool.on_key(ctx, "OK")
    assert tool._monitoring
    tool.on_key(ctx, "OK")
    assert not tool._monitoring
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_on_key_key2_clears_alerts(tool, ctx):
    tool.init(ctx)
    tool._alerts.append({"time": "12:00:00", "score": "-0.1", "pps": "10",
                          "avg_size": "64", "syn_ratio": "0.1", "ports": "5"})
    tool._stats["anomalies"] = 1
    tool.on_key(ctx, "KEY2")
    assert len(tool._alerts) == 0
    assert tool._stats["anomalies"] == 0
    tool.deinit(ctx)


def test_on_key_left_right_switches_view(tool, ctx):
    tool.init(ctx)
    initial = tool._view_idx
    tool.on_key(ctx, "RIGHT")
    assert tool._view_idx == (initial + 1) % 3
    tool.on_key(ctx, "LEFT")
    assert tool._view_idx == initial
    tool.deinit(ctx)


def test_on_key_up_down_scrolls_alerts(tool, ctx):
    tool.init(ctx)
    tool._view_idx = 1  # Alerts view
    tool.on_key(ctx, "DOWN")
    assert tool._scroll == 1
    tool.on_key(ctx, "UP")
    assert tool._scroll == 0
    tool.deinit(ctx)


def test_traffic_features_get_features_empty():
    from tools.system.anomaly_detector import TrafficFeatures
    tf = TrafficFeatures()
    assert tf.get_features() is None


def test_traffic_features_get_features_with_data():
    from tools.system.anomaly_detector import TrafficFeatures
    tf = TrafficFeatures()
    for _ in range(10):
        tf.add_packet(64, 6, 12345, 443, 0x02)
    result = tf.get_features()
    assert result is not None
    assert len(result) == 11
    assert all(isinstance(v, float) for v in result)
