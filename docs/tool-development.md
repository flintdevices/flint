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

    def on_key(self, ctx, key: str) -> str | None:
        # Keys: UP, DOWN, LEFT, RIGHT, OK, TAB, KEY1..KEY5 (number keys 4–8), BACK
        # Return "BACK" to signal the shell to pop the navigation stack.
        if key == "BACK":
            return "BACK"
        return None
```

## Using the HAL

```python
def init(self, ctx) -> None:
    self._ctx = ctx

def _scan(self) -> None:
    aps = self._ctx.hal.wifi_scan()   # blocking — call from worker thread
    self._ctx.hal.storage_set(None, self.id, "last_count", str(len(aps)))
```

## Device capabilities

Before rendering or handling input, check what the current device supports:

```python
def init(self, ctx) -> None:
    self._has_keyboard = ctx.capabilities.has_keyboard
    # display_width and display_height also available if needed
```

- `has_keyboard=True`: Cardputer and emulator — full physical keyboard, single-char key events
- `has_keyboard=False`: Flipper One — directional keys only (UP/DOWN/LEFT/RIGHT/OK/BACK)

The interface must be fully usable on both. Pass `has_keyboard` to widgets that adapt their behavior.

## Keys and footer (ADR-0022)

`OK` runs the primary action, `ESC` (`BACK`) exits, `TAB` moves focus between fields, and the bare number keys **4–8** under the display are the action slots `KEY1`–`KEY5`. `h` opens help. See [tools/CLAUDE.md](../tools/CLAUDE.md#key-assignment-adr-0022) for the full rules.

A screen draws **one** of two footers — never hardcode hint strings inline:

```python
from flint.ui.key_hints import render_action_bar, render_key_hints, HINT_H
from pixie.keys import KEY1, KEY2

def render(self, draw, img):
    # ... draw content above img.height - HINT_H ...
    # Screen with action slots: one label above each physical key (4, 5, …)
    render_action_bar(draw, img, ["Save", "Delete"])
    # …or, for a screen with no slot actions, the text footer:
    # render_key_hints(draw, img, [("OK", "Run"), ("ESC", "Cancel")])

def on_key(self, ctx, key):
    if key == KEY1:
        self._save()
    elif key == KEY2:
        self._delete()
```

`HINT_H` is the height of either footer. Subtract it from your content area to avoid overlap. Action-bar labels must fit 48 px — 6 characters in the device's monospace font.

## Help text (mandatory)

Every tool must define a `help_text` class attribute immediately after `icon`. It is shown when the user presses `h`:

```python
    help_text = """\
# My Tool
One-line description of what the tool does.

# Controls
OK      Primary action
4       Secondary action (if any)
ESC     Exit
"""
```

- Lines starting with `#` are rendered as headings (accent color).
- All other lines are body text. Content scrolls automatically with UP/DOWN.
- **`h` is reserved for help** — `ToolScreen` handles it; never bind it in a tool (ADR-0022).
- A tool with a text field must implement `is_text_editing(self, ctx)` so `h`, 4–8 and f/x/z/c are typed instead of remapped.
- For a rich custom layout, define `help_painter(draw, img, rect) -> int | None` instead.

## Focus management

For screens with multiple interactive elements, use `FocusRing`:

```python
from flint.ui.focus import FocusRing

def init(self, ctx):
    self._focus = FocusRing(count=3)  # 3 focusable elements

def on_key(self, ctx, key) -> str | None:
    if key == "BACK":
        return "BACK"
    if self._focus.wrap(key):   # consumes UP/DOWN, moves focus
        return None
    if self._focus.is_focused(0):
        self._field_a.on_key(key)
    elif self._focus.is_focused(1):
        self._field_b.on_key(key)
    elif self._focus.is_focused(2):
        self._btn.on_key(key)
    return None
```

## Form widgets

All form widgets live under `flint.ui.widgets`.

### Button

```python
from flint.ui.widgets import Button

btn = Button(label="RUN")

# In on_key (when focused):
if btn.on_key(key):   # returns True on OK
    self._run()

# In render:
btn.render(draw, img, rect=(x, y, w, h), focused=self._focus.is_focused(BTN_IDX))
```

### TextInput

Adapts to keyboard availability automatically:

```python
from flint.ui.widgets import TextInput

field = TextInput(label="Host", value="192.168.1.1")

# In on_key:
field.on_key(key, has_keyboard=self._has_keyboard)

# In render:
field.render(draw, img, rect=(x, y, w, h),
             focused=self._focus.is_focused(FIELD_IDX),
             has_keyboard=self._has_keyboard)

# Read value:
host = field.value
```

Keyboard mode: typing a printable character opens the editor immediately and inserts it.
No-keyboard mode: press OK to enter edit mode, then UP/DOWN to cycle characters.

### SelectField

LEFT/RIGHT cycles through a fixed list of choices:

```python
from flint.ui.widgets import SelectField

sel = SelectField(label="Chan", choices=["1", "6", "11"], value="1")

# In on_key:
sel.on_key(key)   # LEFT/RIGHT cycle; returns True if consumed

# In render:
sel.render(draw, img, rect=(x, y, w, h), focused=self._focus.is_focused(SEL_IDX))

channel = sel.value
```

### Modal

Drawn as an overlay on top of the current screen. Not pushed as a separate nav screen.

```python
from flint.ui.widgets import Modal

self._modal = Modal(
    "Confirm", "Send deauth?",
    on_result=self._on_confirm,
)

# In on_key (handle modal first):
def on_key(self, ctx, key) -> str | None:
    if self._modal.active:
        self._modal.on_key(key)
        return None
    if key == "BACK":
        return "BACK"
    # ... normal key handling ...
    return None

# In render (draw modal last):
def render(self, draw, img):
    # ... draw tool content ...
    if self._modal.active:
        self._modal.render(draw, img)

def _on_confirm(self, result: bool) -> None:
    if result:
        self._start_attack()
```

## ShellTool — wrapping Linux CLI utilities

For tools that wrap a Linux binary, inherit from `ShellTool` instead of implementing everything manually:

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class PingTool(ShellTool):
    id = "ping"
    tool_yaml = "tools/net/ping.yaml"

    def display_parser(self, line: str) -> str | None:
        return line  # optional: filter or reformat output lines
```

Generate a YAML skeleton from the binary's `--help`:

```bash
python tools/scripts/gen_yaml.py ping
```

Then review `args_order` and types in the generated YAML.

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
make test   # full suite
make lint   # ruff + mypy
```

Registry tests verify `id`, `name`, `category`, and required methods for all discovered tools.
