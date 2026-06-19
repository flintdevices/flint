from __future__ import annotations
from flint.core.tool import flint_tool


@flint_tool
class DummyTool:
    id = "dummy"
    name = "Dummy"
    category = "System"
    icon = chr(0xF0C3)  # fa-flask
    hidden = True

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, c, img, theme=None) -> None:
        c.rectangle([0, 0, img.width, img.height], fill="black")
        c.text((10, 10), "Dummy tool\nPress BACK to exit", fill="white")

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None
