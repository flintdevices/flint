from __future__ import annotations
from flint.core.tool import flint_tool
from flint.ui.theme import Theme


@flint_tool
class DummyTool:
    id = "dummy"
    name = "Dummy"
    category = "System"
    icon = chr(0xF0C3)  # fa-flask
    help_text = """\
# Dummy Tool
Placeholder tool for testing and development.

# Controls
OK      No-op
BACK    Exit
"""
    hidden = True

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        c.rectangle([0, 0, img.width, img.height], fill=_t.bg)
        c.text((10, 10), "Dummy tool\nPress BACK to exit", fill=_t.fg)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None
