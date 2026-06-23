from __future__ import annotations
import sys


def _fresh():
    """Reload module to reset singleton state between tests."""
    if "flint.notifications" in sys.modules:
        del sys.modules["flint.notifications"]
    import flint.notifications as m
    return m


def test_latest_is_none_initially():
    m = _fresh()
    assert m.latest() is None


def test_post_stores_message():
    m = _fresh()
    m.post("src", "hello")
    assert m.latest() == "src: hello"


def test_post_overwrites_previous():
    m = _fresh()
    m.post("a", "first")
    m.post("b", "second")
    assert m.latest() == "b: second"


def test_clear_resets_to_none():
    m = _fresh()
    m.post("x", "msg")
    m.clear()
    assert m.latest() is None
