from __future__ import annotations
from typing import TYPE_CHECKING

from flint.core import i18n
from flint.core.i18n import tr
from flint.core.prefs import PrefsStore
from flint.shell.categories import CATEGORY_ICONS
from flint.shell.shell_tool import ShellTool
from flint.ui.app_shell import AppShell
from pixie.screens.carousel_screen import CarouselItem, CarouselScreen
from flint.ui.nav_stack import NavStack
from pixie.screens.list_menu_screen import ListMenuItem, ListMenuScreen
from flint.ui.tool_screen import ToolScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.core.registry import Registry
    from PIL import Image

_SHELL_SUBMENU_ICON = chr(0xF120)  # fa-terminal

_PINNED_LAST = ("settings", "system")


def _sort_tools(tools: list) -> list:
    pinned = [t for t in tools if t.name.lower() in _PINNED_LAST]
    others = [t for t in tools if t.name.lower() not in _PINNED_LAST]
    return others + pinned


def _category_icon(cat: str) -> str | None:
    return CATEGORY_ICONS.get(cat)


def _tool_icon(tool_icon: str | None, cat: str) -> str | None:
    if tool_icon:
        return tool_icon
    return CATEGORY_ICONS.get(cat)


def _build_home_carousel(
    registry: "Registry",
    stack: NavStack,
    ctx: "FlintContext",
    show_exit: bool = True,
) -> CarouselScreen:
    categories = registry.categories()

    def open_category(cat_index: int) -> None:
        cat = categories[cat_index]
        all_tools = [t for t in registry.all() if t.category == cat and not getattr(t, "hidden", False)]
        shell_tools = [t for t in all_tools if isinstance(t, ShellTool)]
        regular_tools = _sort_tools([t for t in all_tools if not isinstance(t, ShellTool)])

        items: list[CarouselItem] = [
            CarouselItem(label=tr(t.name), icon=_tool_icon(getattr(t, "icon", None), cat))
            for t in regular_tools
        ]
        # None sentinel marks the Shell Tools submenu slot
        selectors: list = list(regular_tools)

        if shell_tools:
            items.append(CarouselItem(label=tr("Shell Tools"), icon=_SHELL_SUBMENU_ICON))
            selectors.append(None)

        def open_item(idx: int) -> None:
            if selectors[idx] is None:
                sub_items = [
                    CarouselItem(label=tr(t.name), icon=_tool_icon(getattr(t, "icon", None), cat))
                    for t in shell_tools
                ]

                def open_shell_tool(st_idx: int) -> None:
                    stack.push(ToolScreen(shell_tools[st_idx], ctx))

                stack.push(CarouselScreen(items=sub_items, on_select=open_shell_tool, module_name=tr("Shell Tools")))
            else:
                stack.push(ToolScreen(selectors[idx], ctx))

        stack.push(CarouselScreen(items=items, on_select=open_item, module_name=tr(cat)))

    items = [CarouselItem(label=tr(cat), icon=_category_icon(cat)) for cat in categories]
    return CarouselScreen(items=items, on_select=open_category, module_name=tr("Home"), show_exit=show_exit)


def _build_home_list(
    registry: "Registry",
    stack: NavStack,
    ctx: "FlintContext",
    show_exit: bool = True,
) -> ListMenuScreen:
    categories = registry.categories()

    def open_category(cat_index: int) -> None:
        cat = categories[cat_index]
        all_tools = [t for t in registry.all() if t.category == cat and not getattr(t, "hidden", False)]
        shell_tools = [t for t in all_tools if isinstance(t, ShellTool)]
        regular_tools = _sort_tools([t for t in all_tools if not isinstance(t, ShellTool)])

        items: list[ListMenuItem] = [
            ListMenuItem(label=tr(t.name), icon=_tool_icon(getattr(t, "icon", None), cat))
            for t in regular_tools
        ]
        selectors: list = list(regular_tools)

        if shell_tools:
            items.append(ListMenuItem(label=tr("Shell Tools"), icon=_SHELL_SUBMENU_ICON))
            selectors.append(None)

        def open_item(idx: int) -> None:
            if selectors[idx] is None:
                sub_items = [
                    ListMenuItem(label=tr(t.name), icon=_tool_icon(getattr(t, "icon", None), cat))
                    for t in shell_tools
                ]

                def open_shell_tool(st_idx: int) -> None:
                    stack.push(ToolScreen(shell_tools[st_idx], ctx))

                stack.push(ListMenuScreen(items=sub_items, on_select=open_shell_tool, module_name=tr("Shell Tools")))
            else:
                stack.push(ToolScreen(selectors[idx], ctx))

        stack.push(ListMenuScreen(items=items, on_select=open_item, module_name=tr(cat)))

    cat_items = [ListMenuItem(label=tr(cat), icon=_category_icon(cat)) for cat in categories]
    return ListMenuScreen(items=cat_items, on_select=open_category, module_name=tr("Home"), show_exit=show_exit)


class Shell:
    def __init__(
        self,
        ctx: "FlintContext",
        registry: "Registry",
    ) -> None:
        self._ctx = ctx
        self._registry = registry
        self._app_shell = self._build(ctx, registry)
        self._running = True

    def _build(self, ctx: "FlintContext", registry: "Registry") -> AppShell:
        from tools.system.home import HomeTool
        prefs = PrefsStore.load()
        i18n.set_language(prefs.language)
        from flint.hal.capabilities import PixelFormat
        is_eink = (ctx.capabilities.pixel_format == PixelFormat.MONO1BIT)
        if is_eink and prefs.theme not in ("light",):
            prefs.theme = "light"
        theme = prefs.resolve_theme()
        theme.eink = is_eink
        stack = NavStack()
        ctx.nav = stack
        if prefs.menu_mode == "list":
            menu_screen = _build_home_list(registry, stack, ctx, show_exit=not prefs.show_home)
        else:
            menu_screen = _build_home_carousel(registry, stack, ctx, show_exit=not prefs.show_home)  # type: ignore[assignment]
        if prefs.show_home:
            home_tool = HomeTool(menu_screen=menu_screen)
            stack.push(ToolScreen(home_tool, ctx))  # type: ignore[arg-type]
        else:
            stack.push(menu_screen)
        return AppShell(stack, theme, ctx)

    def on_key(self, key: str) -> None:
        result = self._app_shell.on_key(key)
        if result == "RELOAD":
            self._app_shell = self._build(self._ctx, self._registry)
        elif result == "QUIT":
            self.exit()

    def render(self) -> "Image.Image":
        return self._app_shell.render()

    def render_web(self, web_scale: int) -> "Image.Image":
        return self._app_shell.render_web(web_scale)

    def exit(self) -> None:
        self._running = False
