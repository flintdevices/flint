import enum
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.shell.menu import MenuScreen
from flint.shell.tool_screen import ToolScreen


class ShellState(enum.Enum):
    MENU = "menu"
    TOOL = "tool"


class Shell:
    def __init__(self, ctx: FlintContext, registry: Registry):
        self._ctx      = ctx
        self._registry = registry
        self._state    = ShellState.MENU
        self._menu     = MenuScreen(registry)
        self._tool_screen: ToolScreen | None = None
        self._running  = True

    @property
    def state(self) -> ShellState:
        return self._state

    @property
    def active_tool(self):
        if self._tool_screen:
            return self._tool_screen._tool
        return None

    def select_tool(self, tool_id: str) -> None:
        tool = self._registry.get(tool_id)
        if not tool:
            return
        self._tool_screen = ToolScreen(tool, self._ctx)
        self._state = ShellState.TOOL

    def on_key(self, key: str) -> None:
        if self._state == ShellState.MENU:
            tool_id = self._menu.on_key(key)
            if tool_id:
                self.select_tool(tool_id)
        elif self._state == ShellState.TOOL:
            if key == "BACK":
                self.back()
            else:
                if self._tool_screen:
                    self._tool_screen.on_key(key)

    def back(self) -> None:
        if self._tool_screen:
            self._tool_screen.destroy()
            self._tool_screen = None
        self._state = ShellState.MENU

    def exit(self) -> None:
        if self._tool_screen:
            self._tool_screen.destroy()
            self._tool_screen = None
        self._running = False

    def render(self) -> Image.Image:
        img  = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), "black")
        draw = ScaledDraw(img)
        if self._state == ShellState.MENU:
            self._menu.render(draw, img)
        elif self._state == ShellState.TOOL and self._tool_screen:
            self._tool_screen.render(draw, img)
        return img
