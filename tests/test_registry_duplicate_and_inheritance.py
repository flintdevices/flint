"""Regression tests for GitHub issue #151.

Two separate registration bugs in Registry.discover():

1. A duplicate tool id silently replaces the first registration with no
   warning or indication.
2. `_flint_registered` set by `@flint_tool` is a plain class attribute, so
   Python attribute lookup finds it on subclasses too — an undecorated
   subclass of a decorated tool gets auto-registered. `dir(mod)` also picks
   up classes merely imported into a module, so the same class can be
   registered once per importing module.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import logging
import sys
import textwrap

import pytest

from flint.core.registry import Registry

_REGISTRY_LOGGER = "flint.core.registry"


@pytest.fixture
def make_fake_tool_package(tmp_path, monkeypatch):
    """Factory fixture: build a temporary importable package of tool modules.

    Returns a function(pkg_name, {module_name: source}) -> pkg_name. The
    package is importable for the duration of the test; created modules are
    purged from sys.modules on teardown so other tests get a clean slate.
    """
    monkeypatch.syspath_prepend(str(tmp_path))
    created_pkgs: list[str] = []

    def _build(pkg_name: str, modules: dict[str, str]) -> str:
        pkg_dir = tmp_path / pkg_name
        pkg_dir.mkdir()
        (pkg_dir / "__init__.py").write_text("")
        for mod_name, source in modules.items():
            (pkg_dir / f"{mod_name}.py").write_text(textwrap.dedent(source))
        created_pkgs.append(pkg_name)
        return pkg_name

    yield _build

    for pkg_name in created_pkgs:
        for mod in list(sys.modules):
            if mod == pkg_name or mod.startswith(pkg_name + "."):
                del sys.modules[mod]


def test_duplicate_tool_id_warns_and_keeps_only_one(make_fake_tool_package, caplog):
    """Two @flint_tool classes with the same id must not both silently register."""
    pkg = make_fake_tool_package(
        "_dup_id_fixture",
        {
            "mod_a": """
                from flint.core.tool import flint_tool

                @flint_tool
                class ToolA:
                    id = "dupe_tool"
                    name = "Tool A"
                    category = "test"
                    icon = None
                    def init(self, ctx): pass
                    def deinit(self, ctx): pass
                    def render(self, draw, img): pass
                    def on_key(self, ctx, key): pass
            """,
            "mod_b": """
                from flint.core.tool import flint_tool

                @flint_tool
                class ToolB:
                    id = "dupe_tool"
                    name = "Tool B"
                    category = "test"
                    icon = None
                    def init(self, ctx): pass
                    def deinit(self, ctx): pass
                    def render(self, draw, img): pass
                    def on_key(self, ctx, key): pass
            """,
        },
    )

    reg = Registry()
    with caplog.at_level(logging.ERROR, logger=_REGISTRY_LOGGER):
        reg.discover(pkg)

    matches = [t for t in reg.all() if t.id == "dupe_tool"]
    assert len(matches) == 1, "duplicate id must collapse to exactly one registered tool"

    assert "duplicate tool id" in caplog.text.lower()
    assert "dupe_tool" in caplog.text


def test_undecorated_subclass_of_decorated_tool_not_registered(make_fake_tool_package, caplog):
    """A subclass of a @flint_tool class, itself undecorated, must not auto-register.

    The parent class must still register correctly.
    """
    pkg = make_fake_tool_package(
        "_subclass_fixture",
        {
            "mod_parent": """
                from flint.core.tool import flint_tool

                @flint_tool
                class ParentTool:
                    id = "parent_tool_fixture"
                    name = "Parent Tool"
                    category = "test"
                    icon = None
                    def init(self, ctx): pass
                    def deinit(self, ctx): pass
                    def render(self, draw, img): pass
                    def on_key(self, ctx, key): pass
            """,
            "mod_child": """
                from _subclass_fixture.mod_parent import ParentTool

                class ChildTool(ParentTool):
                    id = "child_tool_fixture"
                    name = "Child Tool"
            """,
        },
    )

    reg = Registry()
    with caplog.at_level(logging.ERROR, logger=_REGISTRY_LOGGER):
        reg.discover(pkg)

    ids = [t.id for t in reg.all()]
    assert "parent_tool_fixture" in ids, "decorated parent must still register"
    assert "child_tool_fixture" not in ids, "undecorated subclass must not auto-register"

    # The parent class is also visible via dir(mod_child) (imported name), so
    # this also verifies it isn't re-registered a second time from there.
    assert "duplicate tool id" not in caplog.text.lower()


def test_importing_tool_class_into_another_module_does_not_reregister(make_fake_tool_package, caplog):
    """A module that merely imports an already-registered tool class must not
    register it a second time (dir(mod) picks up imported names too)."""
    pkg = make_fake_tool_package(
        "_import_reuse_fixture",
        {
            "mod_real": """
                from flint.core.tool import flint_tool

                @flint_tool
                class RealTool:
                    id = "import_reuse_tool"
                    name = "Real Tool"
                    category = "test"
                    icon = None
                    def init(self, ctx): pass
                    def deinit(self, ctx): pass
                    def render(self, draw, img): pass
                    def on_key(self, ctx, key): pass
            """,
            "mod_importer": """
                from _import_reuse_fixture.mod_real import RealTool  # noqa: F401
            """,
        },
    )

    reg = Registry()
    with caplog.at_level(logging.ERROR, logger=_REGISTRY_LOGGER):
        reg.discover(pkg)

    matches = [t for t in reg.all() if t.id == "import_reuse_tool"]
    assert len(matches) == 1
    assert "duplicate tool id" not in caplog.text.lower()
