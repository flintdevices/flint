from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.registry import Registry


class MenuScreen:
    def __init__(self, registry: Registry):
        self._registry = registry
        visible = {t.category for t in registry.all() if not getattr(t, "hidden", False)}
        self._categories = [c for c in registry.categories() if c in visible]
        self._cat_index = 0
        self._tool_index = 0
        self._in_category = False

    def on_key(self, key: str) -> str | None:
        """Return tool_id if a tool was selected, else None."""
        if not self._in_category:
            if key == "UP":
                self._cat_index = max(0, self._cat_index - 1)
            elif key == "DOWN":
                self._cat_index = min(len(self._categories) - 1, self._cat_index + 1)
            elif key in ("OK", "RIGHT"):
                self._in_category = True
                self._tool_index = 0
        else:
            tools = self._tools_in_category()
            if key == "UP":
                self._tool_index = max(0, self._tool_index - 1)
            elif key == "DOWN":
                self._tool_index = min(len(tools) - 1, self._tool_index + 1)
            elif key in ("OK", "RIGHT"):
                if tools:
                    return tools[self._tool_index].id
            elif key in ("BACK", "LEFT"):
                self._in_category = False
        return None

    def _tools_in_category(self):
        if not self._categories:
            return []
        cat = self._categories[self._cat_index]
        return [t for t in self._registry.all() if t.category == cat and not getattr(t, "hidden", False)]

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=(10, 10, 30))
        draw.text((4, 4), "FLINT", fill=(200, 200, 255))

        if not self._in_category:
            for i, cat in enumerate(self._categories):
                y = 24 + i * 18
                selected = (i == self._cat_index)
                color = (255, 255, 100) if selected else (180, 180, 180)
                prefix = "> " if selected else "  "
                draw.text((8, y), f"{prefix}{cat}", fill=color)
        else:
            tools = self._tools_in_category()
            cat = self._categories[self._cat_index]
            draw.text((4, 24), cat, fill=(200, 200, 255))
            for i, tool in enumerate(tools):
                y = 44 + i * 18
                selected = (i == self._tool_index)
                color = (255, 255, 100) if selected else (180, 180, 180)
                prefix = "> " if selected else "  "
                draw.text((8, y), f"{prefix}{tool.name}", fill=color)
