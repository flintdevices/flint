# Tool Development Guide

## Minimal tool

```python
from flint.core.tool import flint_tool
from PIL import ImageDraw, Image

@flint_tool
class MyTool:
    id = "my_tool"       # [a-z0-9_], max 32 chars — must be unique
    name = "My Tool"     # display name
    category = "System"  # groups tools in the menu
    icon = None

    def init(self, ctx) -> None:
        # Called when tool is selected. Must return in < 16ms.
        # Start worker threads here for slow operations.
        pass

    def deinit(self, ctx) -> None:
        # Called on BACK or shutdown. Must be idempotent.
        pass

    def render(self, draw, img: Image.Image) -> None:
        # Called every frame. Draw to the 320×170 PIL image.
        draw.rectangle([0, 0, img.width, img.height], fill="black")
        draw.text((4, 4), self.name, fill="white")

    def on_key(self, ctx, key: str) -> None:
        # Keys: UP, DOWN, LEFT, RIGHT, OK, KEY1..KEY5, BACK
        pass
```

## Using the HAL

```python
def init(self, ctx) -> None:
    self._ctx = ctx

def _scan(self) -> None:
    aps = self._ctx.hal.wifi_scan()   # blocking — call from worker thread
    self._ctx.hal.storage_set(None, self.id, "last_count", str(len(aps)))
```

## File placement

```
tools/
  <category>/
    <tool_id>.py   ← one file, one @flint_tool class
```

The registry discovers all `@flint_tool` classes automatically on startup.

## Testing

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_registry.py -v
```

Registry tests verify `id`, `name`, `category`, and required methods for all discovered tools.
