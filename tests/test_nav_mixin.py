from flint.core.nav_mixin import NavigationMixin


class _Tool(NavigationMixin):
    pass


def _tool(root: str = "list") -> _Tool:
    t = _Tool()
    t._nav_init(root)
    return t


def test_current_view_returns_root_after_init():
    t = _tool("list")
    assert t.current_view == "list"


def test_nav_push_changes_current_view():
    t = _tool("list")
    t._nav_push("detail")
    assert t.current_view == "detail"


def test_nav_pop_with_depth_greater_than_one_returns_none():
    t = _tool("list")
    t._nav_push("detail")
    result = t._nav_pop()
    assert result is None


def test_nav_pop_with_depth_greater_than_one_restores_previous_view():
    t = _tool("list")
    t._nav_push("detail")
    t._nav_pop()
    assert t.current_view == "list"


def test_nav_pop_at_root_returns_back():
    t = _tool("list")
    result = t._nav_pop()
    assert result == "BACK"


def test_nav_pop_at_root_keeps_current_view_unchanged():
    t = _tool("list")
    t._nav_pop()
    assert t.current_view == "list"


def test_nav_init_resets_dirty_stack():
    t = _tool("list")
    t._nav_push("detail")
    t._nav_push("edit")
    t._nav_init("list")
    assert t.current_view == "list"
    assert t._nav_pop() == "BACK"


def test_nav_supports_multiple_push_levels():
    t = _tool("home")
    t._nav_push("menu")
    t._nav_push("submenu")
    assert t.current_view == "submenu"
    assert t._nav_pop() is None
    assert t.current_view == "menu"
    assert t._nav_pop() is None
    assert t.current_view == "home"
    assert t._nav_pop() == "BACK"


def test_nav_init_with_different_root():
    t = _tool("WARN")
    t._nav_push("CONFIG")
    t._nav_init("CONFIG")   # re-root; BACK from here exits tool
    assert t.current_view == "CONFIG"
    assert t._nav_pop() == "BACK"
