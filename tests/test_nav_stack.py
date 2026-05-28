import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.ui.nav_stack import NavStack


class FakeScreen:
    def __init__(self, name="fake"):
        self.module_name = name
    def render(self, draw, img, theme): pass
    def on_key(self, key): pass


def test_empty_stack_top_is_none():
    s = NavStack()
    assert s.top() is None

def test_empty_stack_depth_is_zero():
    s = NavStack()
    assert s.depth() == 0

def test_push_increases_depth():
    s = NavStack()
    s.push(FakeScreen())
    assert s.depth() == 1

def test_top_returns_last_pushed():
    s = NavStack()
    a = FakeScreen("a")
    b = FakeScreen("b")
    s.push(a)
    s.push(b)
    assert s.top() is b

def test_pop_returns_top_and_decreases_depth():
    s = NavStack()
    a = FakeScreen("a")
    b = FakeScreen("b")
    s.push(a)
    s.push(b)
    result = s.pop()
    assert result is b
    assert s.depth() == 1
    assert s.top() is a

def test_pop_on_empty_returns_none():
    s = NavStack()
    assert s.pop() is None

def test_pop_single_item_leaves_empty():
    s = NavStack()
    s.push(FakeScreen())
    s.pop()
    assert s.depth() == 0
    assert s.top() is None
