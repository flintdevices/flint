from __future__ import annotations
from typing import TYPE_CHECKING

from flint.display.theme import THEME as _DEFAULT_THEME
from flint.shell.categories import CATEGORY_ICONS
from flint.ui.app_shell import AppShell
from flint.ui.carousel import CarouselItem, CarouselScreen
from flint.ui.nav_stack import NavStack
from flint.ui.theme import Theme
from flint.ui.tool_screen import ToolScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.core.registry import Registry
    from PIL import Image

RICH_UI_TOOL_IDS: frozenset[str] = frozenset({
    "ping", "mtr", "airodump_ng", "nmap", "arp_scan",
})


def _category_icon(cat: str) -> str | None:
    return CATEGORY_ICONS.get(cat)


def _tool_icon(tool_id: str, tool_icon: str | None, cat: str) -> str | None:
    if tool_icon:
        return tool_icon
    return CATEGORY_ICONS.get(cat)


def _build_home_carousel(
    registry: "Registry",
    stack: NavStack,
    ctx: "FlintContext",
) -> CarouselScreen:
    categories = registry.categories()

    def open_category(cat_index: int) -> None:
        cat = categories[cat_index]
        tools = [t for t in registry.all() if t.category == cat and not getattr(t, "hidden", False)]

        def open_tool(tool_index: int) -> None:
            tool = tools[tool_index]
            stack.push(ToolScreen(tool, ctx))

        def _rich_label(tool_id: str, name: str) -> str:
            if tool_id in RICH_UI_TOOL_IDS:
                return f"★ {name}"
            return name

        items = [
            CarouselItem(
                label=_rich_label(t.id, t.name),
                icon=_tool_icon(t.id, getattr(t, "icon", None), cat),
            )
            for t in tools
        ]
        stack.push(CarouselScreen(items=items, on_select=open_tool, module_name=cat))

    items = [CarouselItem(label=cat, icon=_category_icon(cat)) for cat in categories]
    return CarouselScreen(items=items, on_select=open_category, module_name="Home")


class Shell:
    def __init__(
        self,
        ctx: "FlintContext",
        registry: "Registry",
        theme: Theme | None = None,
    ) -> None:
        theme = theme or _DEFAULT_THEME
        stack = NavStack()
        stack.push(_build_home_carousel(registry, stack, ctx))
        self._app_shell = AppShell(stack, theme, ctx)
        self._running = True

    def on_key(self, key: str) -> None:
        self._app_shell.on_key(key)

    def render(self) -> "Image.Image":
        return self._app_shell.render()

    def exit(self) -> None:
        self._running = False
