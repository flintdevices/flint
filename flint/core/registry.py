import importlib
import pkgutil
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.tool import FlintTool

_VALID_ID = re.compile(r"^[a-z0-9_]{1,32}$")


class Registry:
    def __init__(self):
        self._tools: dict[str, "FlintTool"] = {}

    def discover(self, package: str) -> None:
        """Walk package recursively, import every module, collect @flint_tool classes."""
        try:
            pkg = importlib.import_module(package)
        except ImportError:
            return
        pkg_path = getattr(pkg, "__path__", [])
        for finder, name, _ in pkgutil.walk_packages(pkg_path, prefix=package + "."):
            try:
                mod = importlib.import_module(name)
            except Exception:
                continue
            for attr_name in dir(mod):
                obj = getattr(mod, attr_name)
                if (
                    isinstance(obj, type)
                    and getattr(obj, "_flint_registered", False)
                ):
                    try:
                        instance: "FlintTool" = obj()
                        self._validate(instance)
                        self._tools[instance.id] = instance
                    except Exception:
                        pass

    def _validate(self, tool) -> None:
        if not _VALID_ID.match(tool.id):
            raise ValueError(f"Invalid tool id: {tool.id!r}")
        if not tool.name:
            raise ValueError(f"Tool {tool.id} has empty name")
        if not tool.category:
            raise ValueError(f"Tool {tool.id} has empty category")
        for method in ("init", "deinit", "render"):
            if not callable(getattr(tool, method, None)):
                raise ValueError(f"Tool {tool.id} missing method: {method}")

    def all(self) -> list:
        return sorted(self._tools.values(), key=lambda t: t.name.lower())

    def get(self, tool_id: str):
        return self._tools.get(tool_id)

    def categories(self) -> list[str]:
        cats: set[str] = set()
        for t in self._tools.values():
            if not getattr(t, "hidden", False):
                cats.add(t.category)
        _PINNED_LAST = ("settings", "system")
        pinned = [c for p in _PINNED_LAST for c in sorted(cats) if c.lower() == p]
        others = sorted(c for c in cats if c.lower() not in _PINNED_LAST)
        return others + pinned
