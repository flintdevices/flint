import os
os.environ["FLINT_MOCK_HAL"] = "1"

from pixie.soft_keys import SoftKey, SoftKeyBar


def _bar(*labels_actions):
    keys = [SoftKey(label=lbl, action=a) for lbl, a in labels_actions]
    return SoftKeyBar(keys)


def test_initial_focus_is_zero():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    assert bar.focused_index == 0


def test_right_moves_focus():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("RIGHT")
    assert bar.focused_index == 1


def test_right_wraps():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("RIGHT")
    bar.on_key("RIGHT")
    assert bar.focused_index == 0


def test_left_wraps():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("LEFT")
    assert bar.focused_index == 1


def test_ok_returns_action():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("RIGHT")
    result = bar.on_key("OK")
    assert result == "RUN"


def test_ok_on_first_returns_first_action():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    result = bar.on_key("OK")
    assert result == "BACK"


def test_disabled_key_skipped():
    bar = SoftKeyBar([
        SoftKey(label="Skip", action="SKIP", enabled=False),
        SoftKey(label="Start", action="RUN"),
    ])
    # Focus starts at 0 (disabled). on_key RIGHT should land at 1.
    bar.on_key("RIGHT")
    assert bar.focused_index == 1


def test_key1_activates_first_slot_on_cardputer():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"), ("Help", "HELP"))
    result = bar.on_key("KEY1")
    assert result == "BACK"


def test_key2_activates_second_slot():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"), ("Help", "HELP"))
    result = bar.on_key("KEY2")
    assert result == "RUN"


def test_render_does_not_crash():
    from PIL import Image
    from pixie.render_target import MockRenderTarget
    from pixie.theme_provider import MockThemeProvider
    from pixie.capabilities import MockCapabilities
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar.render(draw, img, MockThemeProvider(), caps=MockCapabilities())


def test_render_dpad_mode_does_not_crash():
    from PIL import Image
    from pixie.render_target import MockRenderTarget
    from pixie.theme_provider import MockThemeProvider
    from pixie.capabilities import MockCapabilities
    bar = _bar(("Close", "BACK"), ("Adjust", "ADJUST"), ("Start", "RUN"))
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar.render(draw, img, MockThemeProvider(), caps=MockCapabilities(has_dpad=True, soft_key_count=0))
