from flint.core.tool import flint_tool
from PIL import ImageDraw, Image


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

    def render(self, draw: ImageDraw.ImageDraw, img: Image.Image, theme=None) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill="black")
        draw.text((10, 10), "Dummy tool\nPress BACK to exit", fill="white")

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None
