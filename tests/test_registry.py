import os
os.environ["FLINT_MOCK_HAL"] = "1"

import re
from flint.core.registry import Registry
from flint.core.tool import flint_tool

VALID_ID_RE = re.compile(r"^[a-z0-9_]{1,32}$")


def test_discover_tools():
    reg = Registry()
    reg.discover("tools")
    tools = reg.all()
    assert len(tools) > 0


def test_all_tools_have_valid_id():
    reg = Registry()
    reg.discover("tools")
    for tool in reg.all():
        assert VALID_ID_RE.match(tool.id), f"Invalid tool id: {tool.id!r}"


def test_all_tools_have_name_and_category():
    reg = Registry()
    reg.discover("tools")
    for tool in reg.all():
        assert tool.name, f"Tool {tool.id} has empty name"
        assert tool.category, f"Tool {tool.id} has empty category"


def test_all_tools_have_required_methods():
    reg = Registry()
    reg.discover("tools")
    for tool in reg.all():
        assert callable(getattr(tool, "init", None)),    f"{tool.id}: missing init"
        assert callable(getattr(tool, "deinit", None)),  f"{tool.id}: missing deinit"
        assert callable(getattr(tool, "render", None)),  f"{tool.id}: missing render"


def test_registry_get_by_id():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("dummy")
    assert tool is not None
    assert tool.id == "dummy"


def test_registry_get_missing_returns_none():
    reg = Registry()
    reg.discover("tools")
    assert reg.get("nonexistent_tool") is None


def test_categories():
    reg = Registry()
    reg.discover("tools")
    cats = reg.categories()
    assert isinstance(cats, list)
    assert len(cats) > 0
    assert "system" in [c.lower() for c in cats]


def test_flint_tool_decorator():
    @flint_tool
    class MyTool:
        id = "my_test_tool"
        name = "My Test Tool"
        category = "test"
        icon = None
        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img): pass
        def on_key(self, ctx, key): pass

    assert hasattr(MyTool, "_flint_registered")
    assert MyTool._flint_registered is True


def test_ping_tool_registered():
    reg = Registry()
    reg.discover("tools")
    ids = [t.id for t in reg.all()]
    assert "ping" in ids


def test_traceroute_tool_registered():
    reg = Registry()
    reg.discover("tools")
    ids = [t.id for t in reg.all()]
    assert "traceroute" in ids


def test_ping_tool_has_network_category():
    reg = Registry()
    reg.discover("tools")
    tool = next(t for t in reg.all() if t.id == "ping")
    assert tool.category == "Network"


def test_discover_does_not_import_tools_scripts():
    """tools/scripts/ holds dev utilities, not @flint_tool classes — see issue #153.

    Importing them on every boot wastes time on resource-constrained hardware
    (Pi 3B) for zero benefit, since none of them are registered as tools.
    """
    import sys

    script_modules = [
        "tools.scripts.gen_yaml",
        "tools.scripts.capture_reel",
        "tools.scripts.capture_reel_handson",
        "tools.scripts.capture_screenshots",
        "tools.scripts.convert_irdb_brands",
    ]
    for mod_name in script_modules:
        sys.modules.pop(mod_name, None)
    sys.modules.pop("tools.scripts", None)

    reg = Registry()
    reg.discover("tools")

    for mod_name in script_modules:
        assert mod_name not in sys.modules, (
            f"{mod_name} was imported by Registry.discover — "
            "tools/scripts/ must be excluded from the walk"
        )
