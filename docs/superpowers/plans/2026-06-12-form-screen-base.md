# FormScreenBase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Introduce `FormScreenBase` as the shared parent for all key-value form screens, eliminating duplicated row rendering in `ParamScreen`, `HwSettingsBase`, and `FindMyBeaconTool`, and fixing the missing hints footer in `ParamScreen`.

**Architecture:** `FormScreenBase` owns header (`draw_tool_header`), scrollable rows (xs label / sm value), focused button row, scrollbar, and `render_key_hints` footer. `ParamScreen` and `HwSettingsBase` extend it; `FindMyBeaconTool` also extends it and overrides `_key_hints()` for its TAB hint. `ParamDef` stays as a `FormRow` alias so all YAML-backed tools and `ShellTool` need no changes.

**Tech Stack:** Python, PIL, `flint.ui.primitives` (draw_tool_header, HEADER_H), `flint.ui.key_hints` (render_key_hints, HINT_H), `flint.ui.widgets.scrollbar` (draw_scrollbar), `flint.ui.widgets.string_editor` (StringEditor), `flint.display.theme` tokens.

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `flint/ui/screens/form_screen_base.py` | FormRow dataclass + FormScreenBase class |
| Modify | `flint/ui/screens/param_screen.py` | Extend FormScreenBase; delete render/navigation; keep build_argv |
| Modify | `flint/ui/hw_settings_base.py` | Extend FormScreenBase; delete render/navigation; keep _save |
| Modify | `tools/ble/findmy_beacon.py` | Extend FormScreenBase; override _key_hints; add compat properties |
| Create | `tests/test_form_screen_base.py` | Unit tests for FormScreenBase |
| Modify | `tests/test_param_screen.py` | Remove refs to `_editor` internal (now on base) — tests pass as-is |
| Modify | `tests/test_hw_settings.py` | Update `_source_field` / `_focus_idx` / `_save_focus_idx` refs |
| Modify | `tests/conftest.py` | Pre-import form_screen_base |
| Modify | `flint/.claude/skills/ui-review/SKILL.md` | Add FormScreenBase rules |
| Modify | `flint/.claude/skills/ui-implementation/SKILL.md` | Add FormScreenBase to widget table |

---

## Task 1: FormScreenBase — TDD

**Files:**
- Create: `flint/ui/screens/form_screen_base.py`
- Create: `tests/test_form_screen_base.py`

- [ ] **Step 1.1: Write failing tests**

Create `tests/test_form_screen_base.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.screens.form_screen_base import FormScreenBase, FormRow

ROWS = [
    FormRow(key="host",  label="Host",  type="string", default="8.8.8.8"),
    FormRow(key="count", label="Count", type="int",    default=4, min=1, max=99),
    FormRow(key="proto", label="Proto", type="enum",   default="tcp", choices=["tcp", "udp", "icmp"]),
    FormRow(key="ipv6",  label="IPv6",  type="bool",   default=False),
    FormRow(key="info",  label="Info",  type="readonly", default="n/a"),
]


def _screen(**kw):
    return FormScreenBase("Test", ROWS, **kw)


# --- values ------------------------------------------------------------------

def test_values_returns_defaults():
    s = _screen()
    assert s.values["host"] == "8.8.8.8"
    assert s.values["count"] == 4
    assert s.values["proto"] == "tcp"
    assert s.values["ipv6"] is False


def test_set_value_updates_dict():
    s = _screen()
    s.set_value("host", "1.1.1.1")
    assert s.values["host"] == "1.1.1.1"


# --- navigation --------------------------------------------------------------

def test_initial_index_is_zero():
    assert _screen().selected_index == 0


def test_down_increments():
    s = _screen()
    s.on_key("DOWN")
    assert s.selected_index == 1


def test_up_clamps_at_zero():
    s = _screen()
    s.on_key("UP")
    assert s.selected_index == 0


def test_down_reaches_button():
    s = _screen()
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    assert s.at_button


def test_down_does_not_pass_button():
    s = _screen()
    for _ in range(len(ROWS) + 10):
        s.on_key("DOWN")
    assert s.at_button


def test_up_from_button_reaches_last_row():
    s = _screen()
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    s.on_key("UP")
    assert not s.at_button
    assert s.selected_index == len(ROWS) - 1


def test_tab_jumps_to_button():
    s = _screen()
    s.on_key("TAB")
    assert s.at_button


def test_tab_from_button_jumps_to_first():
    s = _screen()
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    s.on_key("TAB")
    assert s.selected_index == 0


# --- button_label=None -------------------------------------------------------

def test_no_button_down_clamps_at_last_row():
    s = FormScreenBase("T", ROWS, button_label=None)
    for _ in range(len(ROWS) + 5):
        s.on_key("DOWN")
    assert s.selected_index == len(ROWS) - 1
    assert not s.at_button


# --- on_key signals ----------------------------------------------------------

def test_submit_returned_on_ok_at_button():
    s = _screen()
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    assert s.on_key("OK") == "SUBMIT"


def test_back_returned_on_back_key():
    assert _screen().on_key("BACK") == "BACK"


def test_ok_on_row_does_not_submit():
    s = _screen()
    # index 0 is a string row — OK opens editor, not submit
    result = s.on_key("OK")
    assert result != "SUBMIT"


# --- int row -----------------------------------------------------------------

def test_int_right_increments():
    s = _screen()
    s.on_key("DOWN")  # count row (index 1)
    s.on_key("RIGHT")
    assert s.values["count"] == 5


def test_int_left_decrements():
    s = _screen()
    s.on_key("DOWN")
    s.on_key("LEFT")
    assert s.values["count"] == 3


def test_int_clamps_min():
    s = _screen()
    s.on_key("DOWN")
    for _ in range(20):
        s.on_key("LEFT")
    assert s.values["count"] == 1


def test_int_clamps_max():
    s = _screen()
    s.on_key("DOWN")
    for _ in range(200):
        s.on_key("RIGHT")
    assert s.values["count"] == 99


# --- enum row ----------------------------------------------------------------

def test_enum_right_cycles():
    s = _screen()
    s.on_key("DOWN")  # count
    s.on_key("DOWN")  # proto
    s.on_key("RIGHT")
    assert s.values["proto"] == "udp"


def test_enum_wraps():
    s = _screen()
    s.on_key("DOWN")
    s.on_key("DOWN")
    s.on_key("LEFT")  # wrap from tcp → icmp
    assert s.values["proto"] == "icmp"


# --- bool row ----------------------------------------------------------------

def test_bool_right_toggles():
    s = _screen()
    for _ in range(3):
        s.on_key("DOWN")  # ipv6 row (index 3)
    s.on_key("RIGHT")
    assert s.values["ipv6"] is True
    s.on_key("RIGHT")
    assert s.values["ipv6"] is False


# --- readonly row ------------------------------------------------------------

def test_readonly_left_right_does_nothing():
    s = _screen()
    for _ in range(4):
        s.on_key("DOWN")  # info row (index 4)
    original = s.values["info"]
    s.on_key("LEFT")
    s.on_key("RIGHT")
    assert s.values["info"] == original


# --- at_row ------------------------------------------------------------------

def test_at_row_true_when_focused():
    s = _screen()
    assert s.at_row("host")


def test_at_row_false_when_not_focused():
    s = _screen()
    assert not s.at_row("count")


def test_at_row_false_when_at_button():
    s = _screen()
    for _ in range(len(ROWS)):
        s.on_key("DOWN")
    assert not s.at_row("host")


# --- _set_rows ---------------------------------------------------------------

def test_set_rows_resets_state():
    s = _screen()
    s.on_key("DOWN")
    s.on_key("DOWN")
    new_rows = [FormRow("x", "X", "int", 7)]
    s._set_rows(new_rows)
    assert s.selected_index == 0
    assert s.values == {"x": 7}


# --- render ------------------------------------------------------------------

def test_render_does_not_crash():
    s = _screen()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img)


def test_render_no_button_does_not_crash():
    s = FormScreenBase("T", ROWS, button_label=None)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s.render(draw, img)
```

- [ ] **Step 1.2: Run tests to confirm they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_form_screen_base.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'flint.ui.screens.form_screen_base'`

- [ ] **Step 1.3: Implement FormScreenBase**

Create `flint/ui/screens/form_screen_base.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from flint.display.config import DISPLAY_HEIGHT, DISPLAY_WIDTH, ScaledDraw, _default_font
from flint.display.theme import (
    CYAN_500,
    STONE_700,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SIZE,
)
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_tool_header
from flint.ui.widgets.scrollbar import draw_scrollbar
from flint.ui.widgets.string_editor import StringEditor

_ROW_H = 14
_SCROLL_W = 4
_PAD_X = 6
_PAD_Y = 4


@dataclass
class FormRow:
    key: str
    label: str
    type: str  # "string" | "int" | "bool" | "enum" | "iface" | "readonly"
    default: Any
    required: bool = False
    min: int | None = None
    max: int | None = None
    choices: list[str] = field(default_factory=list)
    description: str = ""
    flags: list[str] = field(default_factory=list)


# Backward-compat alias — ShellTool and YAML loading code use ParamDef
ParamDef = FormRow


class FormScreenBase:
    """Base class for key-value form screens.

    Owns: header (draw_tool_header), scrollable rows, focused button row,
    scrollbar, and render_key_hints footer.

    Subclasses override _key_hints() for tool-specific footer entries.
    on_key() returns "SUBMIT" | "BACK" | None.
    """

    def __init__(
        self,
        title: str,
        rows: list[FormRow],
        button_label: str | None = "RUN",
    ) -> None:
        self._title = title
        self._rows = rows
        self._button_label = button_label
        self._values: dict[str, Any] = {r.key: r.default for r in rows}
        self._index: int = 0
        self._scroll_offset: int = 0
        self._editor: StringEditor | None = None

    @property
    def values(self) -> dict[str, Any]:
        return self._values

    @property
    def selected_index(self) -> int:
        return self._index

    @property
    def at_button(self) -> bool:
        if self._button_label is None:
            return False
        return self._index == len(self._rows)

    # Alias kept for backward-compat with existing tests and ShellTool checks
    @property
    def at_run_button(self) -> bool:
        return self.at_button

    def at_row(self, key: str) -> bool:
        """True when the focused row has the given key."""
        if self.at_button or not self._rows:
            return False
        return self._rows[self._index].key == key

    def is_text_editing(self) -> bool:
        return self._editor is not None

    def set_value(self, key: str, value: Any) -> None:
        self._values[key] = value

    def _set_rows(self, rows: list[FormRow]) -> None:
        """Replace rows and reset focus/scroll. Called by subclasses on dynamic rebuild."""
        self._rows = rows
        self._values = {r.key: r.default for r in rows}
        self._index = 0
        self._scroll_offset = 0
        self._editor = None

    def _total_items(self) -> int:
        return len(self._rows) + (1 if self._button_label is not None else 0)

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("▲▼", "Move"), ("◄►", "Change"), ("BACK", "Back")]

    def _follow_selection(self, visible_count: int = 0) -> None:
        if visible_count == 0:
            btn_reserve = (_ROW_H + _PAD_Y * 2) if self._button_label is not None else 0
            content_h = DISPLAY_HEIGHT - HEADER_H - HINT_H - _PAD_Y * 2 - btn_reserve
            visible_count = max(1, content_h // _ROW_H)
        if self._index < self._scroll_offset:
            self._scroll_offset = self._index
        elif self._index >= self._scroll_offset + visible_count:
            self._scroll_offset = self._index - visible_count + 1

    def on_key(self, key: str) -> str | None:
        # String editor intercepts all keys
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                row = self._rows[self._index]
                self._values[row.key] = self._editor.value
                self._editor = None
            elif result is False:
                self._editor = None
            return None

        if key == "BACK":
            return "BACK"

        n = self._total_items()

        if key == "UP":
            self._index = max(0, self._index - 1)
            self._follow_selection()
            return None

        if key == "DOWN":
            self._index = min(n - 1, self._index + 1)
            self._follow_selection()
            return None

        if key == "TAB":
            if self.at_button:
                self._index = 0
            else:
                self._index = n - 1
            self._follow_selection()
            return None

        if self.at_button:
            if key == "OK":
                return "SUBMIT"
            return None

        row = self._rows[self._index]

        if row.type == "readonly":
            return None

        if key == "OK" and row.type == "string":
            self._editor = StringEditor(str(self._values.get(row.key, "")))
            return None

        if key in ("LEFT", "RIGHT"):
            delta = 1 if key == "RIGHT" else -1
            if row.type == "int":
                v = int(self._values[row.key]) + delta
                if row.min is not None:
                    v = max(row.min, v)
                if row.max is not None:
                    v = min(row.max, v)
                self._values[row.key] = v
            elif row.type == "bool":
                self._values[row.key] = not self._values[row.key]
            elif row.type in ("enum", "iface") and row.choices:
                current = self._values[row.key]
                try:
                    idx = row.choices.index(current)
                except ValueError:
                    idx = 0
                self._values[row.key] = row.choices[(idx + delta) % len(row.choices)]

        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        from flint.ui.theme import Theme

        t = theme or Theme()
        w, h = img.width, img.height

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, self._title)

        font_sm = _default_font(TEXT_SIZE["sm"])
        font_xs = _default_font(TEXT_SIZE["xs"])

        btn_reserve = (_ROW_H + _PAD_Y * 2) if self._button_label else 0
        content_top = HEADER_H + _PAD_Y
        content_h = h - content_top - HINT_H - btn_reserve
        visible_count = max(1, content_h // _ROW_H)
        self._follow_selection(visible_count)

        label_x = _PAD_X
        label_w = 80
        value_right = w - _SCROLL_W - _PAD_X
        scrollbar_x = w - _SCROLL_W

        y = content_top
        visible_rows = self._rows[self._scroll_offset: self._scroll_offset + visible_count]
        for rel_i, row in enumerate(visible_rows):
            abs_i = self._scroll_offset + rel_i
            selected = (abs_i == self._index) and not self.at_button

            label_color = t.accent if selected else TEXT_SECONDARY
            draw.text((label_x, y + 2), row.label.upper(), fill=label_color, font=font_xs)

            if selected:
                draw.rectangle(
                    [label_x + label_w - 2, y, value_right, y + _ROW_H - 2],
                    fill=None, outline=STONE_700, width=1,
                )

            val = self._values.get(row.key, "")
            if self._editor is not None and selected and row.type == "string":
                val_display = self._editor.display
            elif selected and row.type not in ("readonly", "string"):
                val_display = f"◄ {val} ►"
            else:
                val_display = str(val)

            val_color = TEXT_PRIMARY if selected else TEXT_MUTED
            try:
                vw = int(draw._draw.textlength(val_display, font=font_sm))
            except Exception:
                vw = len(val_display) * 6
            vx = max(label_x + label_w, value_right - vw)
            draw.text((vx, y + 1), val_display, fill=val_color, font=font_sm)

            y += _ROW_H

        # Scrollbar
        draw_scrollbar(
            draw,
            x=scrollbar_x,
            y_top=content_top,
            height=content_h,
            total=len(self._rows),
            visible=visible_count,
            offset=self._scroll_offset,
        )

        # Scroll arrows
        if self._scroll_offset > 0:
            draw.text((scrollbar_x, content_top), "▲", font=font_xs, fill=TEXT_MUTED)
        if self._scroll_offset + visible_count < len(self._rows):
            draw.text((scrollbar_x, content_top + content_h - _ROW_H), "▼", font=font_xs, fill=TEXT_MUTED)

        # Button row
        if self._button_label:
            by = h - HINT_H - btn_reserve + _PAD_Y
            btn_color = t.accent if self.at_button else TEXT_MUTED
            btn_outline = t.accent if self.at_button else STONE_700
            bx0 = w // 4
            bx1 = w * 3 // 4
            draw.rectangle([bx0, by, bx1, by + _ROW_H], fill=None, outline=btn_outline, width=1)
            try:
                tw = int(draw._draw.textlength(self._button_label, font=font_sm))
            except Exception:
                tw = len(self._button_label) * 6
            draw.text((w // 2 - tw // 2, by + 2), self._button_label, fill=btn_color, font=font_sm)

        render_key_hints(draw, img, self._key_hints())
```

- [ ] **Step 1.4: Run tests to confirm they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_form_screen_base.py -v
```

Expected: all tests PASS.

- [ ] **Step 1.5: Update conftest.py to pre-import**

In `tests/conftest.py`, add after the existing pre-import lines:

```python
import flint.ui.screens.form_screen_base  # noqa: F401
```

- [ ] **Step 1.6: Run full test suite to confirm nothing broken**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest --tb=short -q
```

Expected: same pass count as before (only new tests added, nothing changed yet).

- [ ] **Step 1.7: Commit**

```bash
git add flint/ui/screens/form_screen_base.py tests/test_form_screen_base.py tests/conftest.py
git commit -m "feat(ui): add FormScreenBase + FormRow (issue #157)"
```

---

## Task 2: ParamScreen extends FormScreenBase

**Files:**
- Modify: `flint/ui/screens/param_screen.py`
- Tests in `tests/test_param_screen.py` should pass without changes

- [ ] **Step 2.1: Run existing param_screen tests to establish baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_param_screen.py -v
```

Expected: all tests PASS (baseline before refactor).

- [ ] **Step 2.2: Replace param_screen.py**

Replace the entire file `flint/ui/screens/param_screen.py` with:

```python
from __future__ import annotations

from typing import Any

from flint.ui.screens.form_screen_base import FormRow, FormScreenBase

# ParamDef alias re-exported here for backward compat — ShellTool imports it
ParamDef = FormRow


class ParamScreen(FormScreenBase):
    """Form screen for ShellTool parameter entry.

    Extends FormScreenBase; adds build_argv() for YAML-driven arg construction.
    on_key() translates "SUBMIT" -> "RUN" to preserve the ShellTool contract.
    """

    def __init__(
        self,
        title: str,
        params: list[FormRow],
        args_order: list[str] | None = None,
        binary: str = "",
    ) -> None:
        super().__init__(title, params, button_label="RUN")
        self._args_order = args_order or []
        self._binary = binary

    def on_key(self, key: str) -> str | None:
        result = super().on_key(key)
        if result == "SUBMIT":
            return "RUN"
        return result

    @property
    def module_name(self) -> str:
        return self._title

    def build_argv(self) -> list[str]:
        flag_to_param: dict[str, FormRow] = {}
        for p in self._rows:
            for f in getattr(p, "flags", []):
                flag_to_param[f] = p

        argv: list[str] = []
        if self._binary:
            argv.append(self._binary)

        if not flag_to_param:
            # Legacy positional mode (ping-style: args_order = ["-c", "count", "host"])
            i = 0
            while i < len(self._args_order):
                token = self._args_order[i]
                if token in self._values:
                    argv.append(str(self._values[token]))
                    i += 1
                else:
                    argv.append(token)
                    i += 1
            return argv

        # Flags mode (generated YAMLs)
        emitted: set[str] = set()
        for token in self._args_order:
            if token in emitted:
                continue
            if token in flag_to_param:
                p = flag_to_param[token]
                val = self._values.get(p.key)
                if p.type == "bool":
                    if val:
                        argv.append(token)
                    emitted.add(token)
                else:
                    if val not in (None, "", 0):
                        argv.append(token)
                        argv.append(str(val))
                    emitted.add(token)
            elif token in self._values:
                val = self._values[token]
                p_direct = next((p for p in self._rows if p.key == token), None)
                if p_direct and p_direct.required:
                    argv.append(str(val))
                elif val not in (None, "", 0):
                    argv.append(str(val))
            else:
                argv.append(token)
        return argv
```

- [ ] **Step 2.3: Run param_screen tests to confirm they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_param_screen.py -v
```

Expected: all tests PASS. `_editor` is now on `FormScreenBase` (inherited), `selected_index` and `at_run_button` are properties on `FormScreenBase`.

- [ ] **Step 2.4: Run full test suite**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest --tb=short -q
```

Expected: same pass count as Task 1 baseline.

- [ ] **Step 2.5: Commit**

```bash
git add flint/ui/screens/param_screen.py
git commit -m "refactor(ui): ParamScreen extends FormScreenBase (issue #157)"
```

---

## Task 3: HwSettingsBase extends FormScreenBase

**Files:**
- Modify: `flint/ui/hw_settings_base.py`
- Modify: `tests/test_hw_settings.py`

- [ ] **Step 3.1: Update test_hw_settings.py**

The existing tests access `tool._source_field.choices`, `tool._source_field.value`, `tool._focus_idx`, and `tool._save_focus_idx()`. These need to be updated for the new internals.

Replace `tests/test_hw_settings.py` with:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock
from PIL import Image

from flint.core.hw_config import HwConfigStore
from flint.hal.boards.profile import IrPins
from flint.ui.hw_settings_base import HwSettingsBase
from flint.core.tool import flint_tool


@flint_tool
class _TestSettings(HwSettingsBase):
    id = "test_hw_settings"
    name = "Settings"
    category = "Test"
    hw_category = "ir"
    pins_class = IrPins
    board_pins_attr = "ir_pins"


def _make_ctx(ir_pins=None):
    caps = MagicMock()
    caps.has_keyboard = True
    caps.display_width = 320
    caps.display_height = 170
    profile = MagicMock()
    profile.ir_pins = ir_pins
    ctx = MagicMock()
    ctx.capabilities = caps
    ctx.hal.capabilities.return_value = caps
    ctx.profile = profile
    return ctx


def test_init_loads_hw_config(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    tool.init(_make_ctx())
    assert tool._slot.source == "none"


def test_source_choices_no_onboard():
    tool = _TestSettings()
    tool.init(_make_ctx(ir_pins=None))
    # Source row is rows[0]; its choices should not contain "Onboard"
    source_row = tool._rows[0]
    assert "Onboard" not in source_row.choices


def test_source_choices_with_onboard():
    tool = _TestSettings()
    tool.init(_make_ctx(ir_pins=IrPins(tx_gpio=12)))
    source_row = tool._rows[0]
    assert "Onboard" in source_row.choices


def test_on_key_left_right_changes_source(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx(ir_pins=None)
    tool.init(ctx)
    initial = tool.values.get("source")
    tool.on_key(ctx, "RIGHT")
    # Only meaningful if more than one choice
    source_row = tool._rows[0]
    if len(source_row.choices) > 1:
        assert tool.values.get("source") != initial


def test_on_key_back_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"


def test_on_key_ok_saves_and_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    # Navigate to Save button
    tool._index = tool._total_items() - 1
    result = tool.on_key(ctx, "OK")
    assert result == "BACK"
    loaded = HwConfigStore.load()
    assert loaded.ir.source == tool._slot.source


def test_render_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx(ir_pins=IrPins(tx_gpio=12))
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_deinit_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)
```

- [ ] **Step 3.2: Run updated hw_settings tests to confirm they fail (expected — HwSettingsBase not migrated yet)**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hw_settings.py -v 2>&1 | head -30
```

Expected: tests that reference `tool._rows`, `tool.values`, `tool._total_items()` will fail with AttributeError.

- [ ] **Step 3.3: Replace hw_settings_base.py**

Replace the entire file `flint/ui/hw_settings_base.py` with:

```python
from __future__ import annotations

import dataclasses
from typing import Any

from PIL import Image

from flint.core.hw_config import HwConfigStore, HwSlotConfig
from flint.display.config import ScaledDraw
from flint.display.theme import TEXT_SIZE
from flint.ui.primitives import HEADER_H, draw_badge
from flint.ui.screens.form_screen_base import FormRow, FormScreenBase

_SOURCE_ONBOARD  = "Onboard"
_SOURCE_EXTERNAL = "External"
_SOURCE_NONE     = "None"

_BADGE_VARIANT = {
    "onboard":  "success",
    "external": "cyan",
    "none":     "muted",
}

_SOURCE_KEY = {
    _SOURCE_ONBOARD:  "onboard",
    _SOURCE_EXTERNAL: "external",
    _SOURCE_NONE:     "none",
}


def _pins_fields(pins_class: type) -> tuple[dataclasses.Field, ...]:
    return dataclasses.fields(pins_class)


class HwSettingsBase(FormScreenBase):
    """Base class for per-category hardware settings tools.

    Subclasses declare only class-level attributes:
        hw_category:     str  — key in HwConfig ("ir", "gps", etc.)
        pins_class:      type — frozen dataclass whose fields drive the pin form
        board_pins_attr: str  — attribute name on BoardProfile (e.g. "ir_pins")
    """

    category: str
    hw_category: str
    pins_class: type
    board_pins_attr: str

    def __init__(self) -> None:
        super().__init__("", [], button_label="SAVE")
        self._slot: HwSlotConfig = HwSlotConfig()
        self._profile: Any = None
        self._last_source: str = ""

    def init(self, ctx: Any) -> None:
        cfg = HwConfigStore.load()
        self._slot = getattr(cfg, self.hw_category)
        self._profile = getattr(ctx, "profile", None)

        has_onboard = self._onboard_pins() is not None
        choices = ([_SOURCE_ONBOARD] if has_onboard else []) + [_SOURCE_EXTERNAL, _SOURCE_NONE]
        label_map = {v: k for k, v in _SOURCE_KEY.items()}
        current_label = label_map.get(self._slot.source, _SOURCE_NONE)
        if current_label not in choices:
            current_label = choices[0]

        self._title = f"{self.category.upper()} SETTINGS"
        self._set_rows(self._build_rows(choices, current_label))
        self._last_source = self.values.get("source", "")

    def deinit(self, ctx: Any) -> None:
        pass

    def on_key(self, ctx: Any, key: str) -> str | None:
        result = super().on_key(key)
        if result == "SUBMIT":
            self._save(ctx)
            return "BACK"
        if result == "BACK":
            return "BACK"
        # Rebuild rows when source selection changes
        new_source = self.values.get("source", "")
        if new_source != self._last_source:
            self._last_source = new_source
            choices = self._rows[0].choices  # preserve current choices list
            self._set_rows(self._build_rows(choices, new_source))
            # Restore focus to source row after rebuild
            self._index = 0
        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        super().render(draw, img, theme)
        self._draw_source_badge(draw, img)

    def _build_rows(self, choices: list[str], current_source: str) -> list[FormRow]:
        rows: list[FormRow] = [
            FormRow("source", "Source", "enum", current_source, choices=list(choices))
        ]
        if current_source == _SOURCE_EXTERNAL:
            for f in _pins_fields(self.pins_class):
                rows.append(FormRow(f.name, f.name, "int", 0, min=0))
        elif current_source == _SOURCE_ONBOARD:
            onboard = self._onboard_pins()
            if onboard is not None:
                for f in _pins_fields(type(onboard)):
                    val = getattr(onboard, f.name, None)
                    rows.append(FormRow(f.name, f.name, "readonly", str(val) if val is not None else "—"))
        return rows

    def _draw_source_badge(self, draw: ScaledDraw, img: Image.Image) -> None:
        source_key = _SOURCE_KEY.get(self.values.get("source", ""), "none")
        variant = _BADGE_VARIANT.get(source_key, "muted")
        label = source_key.upper()
        badge_w = len(label) * 6 + 8
        w = img.width
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), label, variant=variant)

    def _onboard_pins(self) -> Any:
        if self._profile is None:
            return None
        return getattr(self._profile, self.board_pins_attr, None)

    def _save(self, ctx: Any) -> None:
        source_label = self.values.get("source", _SOURCE_NONE)
        source_key = _SOURCE_KEY.get(source_label, "none")
        pins: dict = {}
        if source_label == _SOURCE_EXTERNAL:
            for f in _pins_fields(self.pins_class):
                raw = self.values.get(f.name, "")
                if raw not in (None, "", 0):
                    try:
                        pins[f.name] = int(raw)
                    except (ValueError, TypeError):
                        pins[f.name] = raw
        cfg = HwConfigStore.load()
        setattr(cfg, self.hw_category, HwSlotConfig(source=source_key, pins=pins))
        HwConfigStore.save(cfg)
        self._slot = HwSlotConfig(source=source_key, pins=pins)
```

- [ ] **Step 3.4: Run hw_settings tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hw_settings.py -v
```

Expected: all tests PASS.

- [ ] **Step 3.5: Run full test suite**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest --tb=short -q
```

Expected: same pass count.

- [ ] **Step 3.6: Commit**

```bash
git add flint/ui/hw_settings_base.py tests/test_hw_settings.py
git commit -m "refactor(ui): HwSettingsBase extends FormScreenBase (issue #157)"
```

---

## Task 4: FindMyBeaconTool extends FormScreenBase

**Files:**
- Modify: `tools/ble/findmy_beacon.py`
- `tests/test_findmy_beacon.py` passes without changes (compat properties added)

- [ ] **Step 4.1: Run existing findmy_beacon tests to establish baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_beacon.py -v
```

Expected: all tests PASS.

- [ ] **Step 4.2: Replace findmy_beacon.py**

Replace the entire file `tools/ble/findmy_beacon.py` with the version below.  
Key compat properties added so existing tests need no changes:
- `_cursor` / `_cursor.setter` → alias for `_index`
- `_num_rows` → `len(self._rows)`
- `_tag_type_idx` / setter → index into `_TAG_TYPES` via `values["tag_type"]`
- `_interval_idx` / setter → index into `_INTERVALS` via `values["interval_idx"]` (stored as int index for persistence parity)
- `_tx_idx` / setter → index into `_TX_POWERS`

```python
from __future__ import annotations

import threading
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import ERROR, WARNING, TEXT_SIZE
from flint.ui.key_hints import HINT_H
from flint.ui.primitives import HEADER_H, draw_badge
from flint.ui.screens.form_screen_base import FormRow, FormScreenBase
from flint.ble.findmy_runtime import FINDMY_RUNTIME

_TAG_APPLE   = "AirTag"
_TAG_SAMSUNG = "Samsung"
_TAG_TILE    = "Tile"


def _build_apple_payload(pub_key_x: bytes) -> bytes:
    adv = bytearray(31)
    adv[0] = 0x1E
    adv[1] = 0xFF
    adv[2] = 0x4C
    adv[3] = 0x00
    adv[4] = 0x12
    adv[5] = 0x19
    adv[6] = 0x00
    adv[7:29] = pub_key_x[6:28]
    adv[29] = (pub_key_x[0] >> 6) & 0x03
    adv[30] = 0x00
    return bytes(adv)


def _build_samsung_payload(pub_key_x: bytes) -> bytes:
    adv = bytearray(31)
    adv[0] = 0x1E
    adv[1] = 0xFF
    adv[2] = 0x75
    adv[3] = 0x00
    adv[4] = 0x42
    adv[5:11] = pub_key_x[:6]
    return bytes(adv)


def _build_tile_payload(pub_key_x: bytes) -> bytes:
    adv = bytearray(21)
    adv[0] = 0x14
    adv[1] = 0xFF
    adv[2] = 0xE0
    adv[3] = 0x05
    adv[4:10] = pub_key_x[:6]
    return bytes(adv)


def _mac_from_key(pub_key_x: bytes) -> str:
    mac_bytes = bytearray(pub_key_x[:6])
    mac_bytes[0] |= 0xC0
    return ":".join(f"{b:02X}" for b in mac_bytes)


def _generate_keypair() -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.asymmetric import ec
    private_key = ec.generate_private_key(ec.SECP224R1())
    pub_x = private_key.public_key().public_numbers().x.to_bytes(28, "big")
    priv_bytes = private_key.private_bytes_raw()
    return priv_bytes, pub_x


_TAG_TYPES  = [_TAG_APPLE, _TAG_SAMSUNG, _TAG_TILE]
_INTERVALS  = [1, 2, 5, 10]
_TX_POWERS  = [0, -4, -8, -12]
_TX_LABELS  = ["+0 dBm", "-4 dBm", "-8 dBm", "-12 dBm"]


@flint_tool
class FindMyBeaconTool(FormScreenBase):
    id       = "findmy_beacon"
    name     = "FindMy Beacon"
    category = "Bluetooth"
    icon     = chr(0xF3C5)

    def __init__(self) -> None:
        rows = [
            FormRow("tag_type",     "TAG TYPE", "enum",     _TAG_APPLE,  choices=list(_TAG_TYPES)),
            FormRow("interval_idx", "INTERVAL", "enum",     "2s",        choices=["1s", "2s", "5s", "10s"]),
            FormRow("tx_idx",       "TX POWER", "enum",     "+0 dBm",    choices=list(_TX_LABELS)),
            FormRow("mac",          "MAC",       "readonly", "GENERATING..."),
        ]
        super().__init__("FINDMY BEACON", rows, button_label=None)
        self._lock = threading.Lock()
        self._pub_key_x: bytes | None = None
        self._error: str | None = None
        self._ctx: Any = None

    # --- compat properties (tests access these directly) ---------------------

    @property
    def _cursor(self) -> int:
        return self._index

    @_cursor.setter
    def _cursor(self, v: int) -> None:
        self._index = v

    @property
    def _num_rows(self) -> int:
        return len(self._rows)

    @property
    def _tag_type_idx(self) -> int:
        tag = self.values.get("tag_type", _TAG_APPLE)
        try:
            return _TAG_TYPES.index(tag)
        except ValueError:
            return 0

    @_tag_type_idx.setter
    def _tag_type_idx(self, v: int) -> None:
        self.set_value("tag_type", _TAG_TYPES[v % len(_TAG_TYPES)])

    @property
    def _interval_idx(self) -> int:
        label = self.values.get("interval_idx", "2s")
        labels = ["1s", "2s", "5s", "10s"]
        try:
            return labels.index(label)
        except ValueError:
            return 1

    @_interval_idx.setter
    def _interval_idx(self, v: int) -> None:
        labels = ["1s", "2s", "5s", "10s"]
        self.set_value("interval_idx", labels[v % len(labels)])

    @property
    def _tx_idx(self) -> int:
        label = self.values.get("tx_idx", "+0 dBm")
        try:
            return _TX_LABELS.index(label)
        except ValueError:
            return 0

    @_tx_idx.setter
    def _tx_idx(self, v: int) -> None:
        self.set_value("tx_idx", _TX_LABELS[v % len(_TX_LABELS)])

    # --- tool contract -------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        tag_idx      = int(ctx.hal.storage_get(None, "findmy_beacon", "tag_type")      or "0")
        interval_idx = int(ctx.hal.storage_get(None, "findmy_beacon", "interval_idx")  or "1")
        tx_idx       = int(ctx.hal.storage_get(None, "findmy_beacon", "tx_power_idx")  or "0")
        self._tag_type_idx  = tag_idx
        self._interval_idx  = interval_idx
        self._tx_idx        = tx_idx

        was_active = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"

        if was_active and not FINDMY_RUNTIME.active:
            threading.Thread(target=self._generate_key_and_resume, args=(ctx,), daemon=True).start()
        else:
            threading.Thread(target=self._generate_key, daemon=True).start()

        if hasattr(ctx, "status_icons") and isinstance(ctx.status_icons, list):
            if FINDMY_RUNTIME.active and self.icon not in ctx.status_icons:
                ctx.status_icons.append(self.icon)

    def deinit(self, ctx: Any) -> None:
        pass  # beacon outlives the tool screen by design

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key in ("TAB", "KEY1"):
            self._toggle_beacon()
            return None
        if key in ("LEFT", "RIGHT") and self.at_row("mac"):
            self._regen_key()
            return None
        # LEFT/RIGHT on enum rows — persist after change
        prev_tag      = self._tag_type_idx
        prev_interval = self._interval_idx
        prev_tx       = self._tx_idx
        result = super().on_key(key)
        if self._tag_type_idx != prev_tag:
            ctx.hal.storage_set(None, "findmy_beacon", "tag_type", str(self._tag_type_idx))
        if self._interval_idx != prev_interval:
            ctx.hal.storage_set(None, "findmy_beacon", "interval_idx", str(self._interval_idx))
        if self._tx_idx != prev_tx:
            ctx.hal.storage_set(None, "findmy_beacon", "tx_power_idx", str(self._tx_idx))
        return result

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        super().render(draw, img, theme)
        self._draw_status_badge(draw, img)
        self._draw_hints_overlay(draw, img)

    # --- key hints -----------------------------------------------------------

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("TAB", "Toggle"), ("◄►", "Change"), ("▲▼", "Move"), ("BACK", "Exit")]

    # --- internals -----------------------------------------------------------

    def _draw_status_badge(self, draw: ScaledDraw, img: Image.Image) -> None:
        active = FINDMY_RUNTIME.active
        label = "ACTIVE" if active else "IDLE"
        variant = "success" if active else "muted"
        badge_w = len(label) * 6 + 8
        w = img.width
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), label, variant=variant)

    def _draw_hints_overlay(self, draw: ScaledDraw, img: Image.Image) -> None:
        from flint.display.config import _default_font
        font_xs = _default_font(TEXT_SIZE["xs"])
        h = img.height
        if self._error:
            draw.text((4, h - HINT_H - 14), self._error[:48], font=font_xs, fill=ERROR)
        if self.at_row("mac"):
            draw.text((4, h - HINT_H - 28), "◄ ► regen key", font=font_xs, fill=WARNING)

    def _generate_key(self) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self.set_value("mac", _mac_from_key(pub_x))
            self._error = None
        except Exception as e:
            self._error = f"keygen: {e}"

    def _generate_key_and_resume(self, ctx: Any) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self.set_value("mac", _mac_from_key(pub_x))
            mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
            interval_ms = _INTERVALS[self._interval_idx] * 1000
            ctx.hal.bt_findmy_advertise(mac, payload, interval_ms)
            FINDMY_RUNTIME.mark_active()
            if hasattr(ctx, "status_icons") and isinstance(ctx.status_icons, list):
                if self.icon not in ctx.status_icons:
                    ctx.status_icons.append(self.icon)
            self._error = None
        except Exception as e:
            self._error = str(e)

    def _regen_key(self) -> None:
        threading.Thread(target=self._generate_key, daemon=True).start()
        if FINDMY_RUNTIME.active and self._ctx is not None:
            try:
                self._ctx.hal.bt_findmy_stop()
                FINDMY_RUNTIME.mark_stopped()
                threading.Thread(target=self._toggle_beacon, daemon=True).start()
            except Exception as e:
                self._error = str(e)

    def _toggle_beacon(self) -> None:
        if self._ctx is None:
            return
        if FINDMY_RUNTIME.active:
            try:
                self._ctx.hal.bt_findmy_stop()
                FINDMY_RUNTIME.mark_stopped()
                self._ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "0")
                if hasattr(self._ctx, "status_icons") and isinstance(self._ctx.status_icons, list):
                    if self.icon in self._ctx.status_icons:
                        self._ctx.status_icons.remove(self.icon)
            except Exception as e:
                self._error = str(e)
        else:
            with self._lock:
                if self._pub_key_x is None:
                    self._error = "key not ready"
                    return
                pub_x = self._pub_key_x
            try:
                mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
                interval_ms = _INTERVALS[self._interval_idx] * 1000
                self._ctx.hal.bt_findmy_advertise(mac, payload, interval_ms)
                FINDMY_RUNTIME.mark_active()
                self._ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "1")
                if hasattr(self._ctx, "status_icons") and isinstance(self._ctx.status_icons, list):
                    if self.icon not in self._ctx.status_icons:
                        self._ctx.status_icons.append(self.icon)
                self._error = None
            except Exception as e:
                self._error = str(e)

    def _build_beacon_for_tag(self, tag_idx: int) -> tuple[str, bytes]:
        with self._lock:
            if self._pub_key_x is None:
                raise RuntimeError("no public key yet")
            pub_x = self._pub_key_x
        tag = _TAG_TYPES[tag_idx % len(_TAG_TYPES)]
        if tag == _TAG_APPLE:
            payload = _build_apple_payload(pub_x)
        elif tag == _TAG_SAMSUNG:
            payload = _build_samsung_payload(pub_x)
        else:
            payload = _build_tile_payload(pub_x)
        mac = _mac_from_key(pub_x)
        return mac, payload
```

- [ ] **Step 4.3: Run findmy_beacon tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_beacon.py -v
```

Expected: all tests PASS (compat properties keep `_cursor`, `_num_rows`, `_tag_type_idx`, `_interval_idx`, `_tx_idx` working).

- [ ] **Step 4.4: Run full test suite**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest --tb=short -q
```

Expected: same pass count.

- [ ] **Step 4.5: Run lint**

```bash
.venv/bin/ruff check flint/ui/screens/form_screen_base.py flint/ui/hw_settings_base.py tools/ble/findmy_beacon.py && .venv/bin/mypy flint/ui/screens/form_screen_base.py flint/ui/hw_settings_base.py --ignore-missing-imports
```

Fix any errors before committing.

- [ ] **Step 4.6: Commit**

```bash
git add tools/ble/findmy_beacon.py
git commit -m "refactor(ble): FindMyBeaconTool extends FormScreenBase (issue #157)"
```

---

## Task 5: Update ui-review and ui-implementation skills

**Files:**
- Modify: `flint/.claude/skills/ui-review/SKILL.md`
- Modify: `flint/.claude/skills/ui-implementation/SKILL.md`

- [ ] **Step 5.1: Add FormScreenBase rules to ui-review skill**

In `flint/.claude/skills/ui-review/SKILL.md`, locate the checklist section (Step 3) and add a new section **3F — Form Screens** after the existing sections:

```markdown
### 3F — Form Screens

| # | Check | Result |
|---|-------|--------|
| F1 | Any tool screen with key-value rows + a submit action extends `FormScreenBase` from `flint.ui.screens.form_screen_base` — custom row rendering in `render()` is a violation | |
| F2 | No hardcoded `"[OK] RUN"`, `"[  SAVE  ]"`, or similar inline button strings in `render()` — button row comes from `button_label` param | |
| F3 | No direct `render_key_hints()` call inside a `FormScreenBase` subclass `render()` — call `super().render()` and override `_key_hints()` instead | |
| F4 | `button_label=None` used when action is triggered by a key hint (TAB, KEY1) rather than a focused submit row | |
| F5 | `readonly` FormRow type used for display-only fields that must not respond to LEFT/RIGHT | |
```

Also update Step 1 to add `flint/ui/screens/form_screen_base.py` to the context files list:

```markdown
5. `flint/ui/screens/form_screen_base.py` — FormRow types, FormScreenBase API, button_label semantics
```

- [ ] **Step 5.2: Update ui-implementation skill widget table**

In `flint/.claude/skills/ui-implementation/SKILL.md`, in Step 3 (Widget selection), find the table row:

```
| Form with multiple fields + RUN | `ParamScreen` |
```

Replace it with:

```
| Form with key-value fields + action button | `FormScreenBase` (or `ParamScreen` for YAML-driven ShellTools) |
```

Then add a new Step 3B below Step 3:

```markdown
### Step 3B — FormScreenBase quick guide

Use `FormScreenBase` when your tool needs a scrollable key-value form with an optional action button.

```python
from flint.ui.screens.form_screen_base import FormRow, FormScreenBase
from flint.core.tool import flint_tool

@flint_tool
class MyTool(FormScreenBase):
    id = "my_tool"
    name = "My Tool"
    category = "System"
    icon = None

    def __init__(self):
        rows = [
            FormRow("host",    "Host",    "string", ""),
            FormRow("timeout", "Timeout", "int",    5, min=1, max=60),
            FormRow("proto",   "Proto",   "enum",   "tcp", choices=["tcp","udp"]),
            FormRow("status",  "Status",  "readonly", "idle"),
        ]
        super().__init__("MY TOOL", rows, button_label="RUN")

    def _key_hints(self):
        # Override to add tool-specific hints before the defaults
        return [("TAB", "Start")] + super()._key_hints()

    def init(self, ctx): pass
    def deinit(self, ctx): pass

    def on_key(self, ctx, key):
        if key == "TAB":
            self._start()
            return None
        result = super().on_key(key)   # passes only `key`, not `ctx`
        if result == "SUBMIT":
            self._start()
        return result

    def render(self, draw, img, theme=None):
        super().render(draw, img, theme)
        # draw overlays here (badges, status text) after super call
```

**FormRow types:** `string` (StringEditor on OK), `int` (LEFT/RIGHT ±1, min/max), `bool` (LEFT/RIGHT toggle), `enum`/`iface` (LEFT/RIGHT cycle choices), `readonly` (display only, no LEFT/RIGHT).

**`button_label=None`:** suppresses the submit row. Use when action is key-triggered (TAB/KEY1).

**`on_key` signature note:** `FormScreenBase.on_key(key)` takes only `key`. Tool `on_key(ctx, key)` should call `super().on_key(key)` — not `super().on_key(ctx, key)`.
```

- [ ] **Step 5.3: Commit skill updates**

```bash
git add flint/.claude/skills/ui-review/SKILL.md flint/.claude/skills/ui-implementation/SKILL.md
git commit -m "docs(skills): update ui-review and ui-implementation for FormScreenBase (issue #157)"
```

---

## Task 6: GitHub issue + final verification

- [ ] **Step 6.1: Run full test suite and lint**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest --tb=short -q
```

```bash
make lint
```

Both must pass clean.

- [ ] **Step 6.2: Create GitHub issue for remaining tool migrations**

```bash
gh issue create \
  --title "Migrate remaining tools with custom form layouts to FormScreenBase" \
  --label "ui" \
  --body "$(cat <<'EOF'
## Context

Issue #157 introduced `FormScreenBase` as the unified parent for key-value form screens.
`ParamScreen`, `HwSettingsBase`, and `FindMyBeaconTool` have been migrated.

## Remaining tools to audit

Inspect every `render()` method in the following directories for custom key-value row drawing that should use `FormScreenBase` instead:

- `tools/wifi/` — check for inline key-value rows or custom header drawing
- `tools/net/` — same
- `tools/system/` — same
- any tool in `tools/` whose `render()` calls `draw.text` for label+value pairs without delegating to a screen class

## Definition of done

Each migrated tool:
- Extends `FormScreenBase` (or delegates to a `FormScreenBase` instance if it has its own non-form render logic)
- Passes `make lint` and `make test`
- Uses `_key_hints()` override for tool-specific footer entries
- Has no hardcoded `"[OK] ..."` strings or manual header drawing
EOF
)"
```

- [ ] **Step 6.3: Final commit (if any uncommitted changes)**

```bash
git status
# commit anything remaining
```
