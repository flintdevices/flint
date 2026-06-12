# FormScreenBase Design

**Issue:** #157 — ui: use ShellTool to create a generic ui with input and buttons style  
**Date:** 2026-06-12

## Problem

Three separate implementations render key-value form screens in flint:

1. `ParamScreen` — ShellTool params + RUN button, no `render_key_hints` footer, hardcoded `"[OK] RUN"` string
2. `HwSettingsBase` — hardware pin config + SAVE button, own header/row/hints drawing
3. `FindMyBeaconTool` — 4 config rows, custom header (`draw.rectangle` + manual title), no `draw_tool_header`

Each duplicates row layout, font choices, scrollbar, and focus management. Font sizes are inconsistent between them. The goal is a single `FormScreenBase` that all three build on, so future tools declare rows and focus on functionality.

## Approach

**Approach A (chosen):** `FormScreenBase` as a base class. `ParamScreen` and `HwSettingsBase` extend it. `FindMyBeaconTool` also extends it. All form rendering moves to `FormScreenBase`.

## FormRow

Replaces `ParamDef`. `ParamDef` stays as a backward-compat alias.

```python
@dataclass
class FormRow:
    key: str
    label: str
    type: str        # "string" | "int" | "bool" | "enum" | "iface" | "readonly"
    default: Any
    choices: list[str] = field(default_factory=list)
    min: int | None = None
    max: int | None = None
    description: str = ""
    flags: list[str] = field(default_factory=list)
```

`readonly` type: value is displayed but LEFT/RIGHT does not cycle it. Callers update the value via `set_value(key, value)`.

## FormScreenBase

**File:** `flint/ui/screens/form_screen_base.py`

### Interface

```python
class FormScreenBase:
    def __init__(
        self,
        title: str,
        rows: list[FormRow],
        button_label: str | None = "RUN",
    ) -> None: ...

    def on_key(self, key: str) -> str | None:
        # Returns: "SUBMIT" | "BACK" | None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None: ...

    @property
    def values(self) -> dict[str, Any]: ...

    @property
    def at_button(self) -> bool: ...

    def is_text_editing(self) -> bool: ...

    def set_value(self, key: str, value: Any) -> None: ...

    def at_row(self, key: str) -> bool:
        # True when focus is on the row with the given key.
        # Used by subclasses to intercept key events on specific rows.

    def _set_rows(self, rows: list[FormRow]) -> None:
        # Rebuilds rows; resets focus and scroll. Used by HwSettingsBase
        # when Source changes (Onboard / External / None).

    def _key_hints(self) -> list[tuple[str, str]]:
        # Override to customize footer hints.
        # Default: [("▲▼", "Move"), ("◄►", "Change"), ("BACK", "Back")]
```

### Layout

```
┌─────────────────────────────────┐  ← draw_tool_header  (HEADER_H = 18 px)
│ TOOL NAME          [BADGE]      │    (badge drawn by subclass after super().render())
├─────────────────────────────────┤
│ LABEL xs    value sm            │  ← unselected row
│ LABEL xs  ◄ value sm ►          │  ← selected cyclic row (accent color)
│   ...                           │
│ ┌──────────────────────────┐    │
│ │          RUN             │    │  ← button row: bordered, accent when focused
│ └──────────────────────────┘    │
│ description text xs (muted)     │  ← optional, shown above button row
├─────────────────────────────────┤
│ [▲▼] Move  [◄►] Change  [BACK] │  ← render_key_hints  (HINT_H = 13 px)
└─────────────────────────────────┘
```

### Font convention

- Row labels: `TEXT_SIZE["xs"]`, `TEXT_SECONDARY` (unselected) / accent (selected)
- Row values: `TEXT_SIZE["sm"]`, `TEXT_MUTED` (unselected) / `TEXT_PRIMARY` (selected)
- Button label: `TEXT_SIZE["sm"]`
- Description: `TEXT_SIZE["xs"]`, `TEXT_MUTED`

### button_label=None

When `button_label=None`, no button row is rendered. Navigation wraps between the data rows only. Use for tools where the action is triggered by a key hint (e.g. TAB) rather than a submit button.

### on_key signals

| Return value | Meaning |
|---|---|
| `"SUBMIT"` | Button row activated (OK pressed while focused) |
| `"BACK"` | BACK key pressed |
| `None` | Key consumed internally or ignored |

### Scrollbar

Uses existing `draw_scrollbar` widget. Scrollbar column reserved on right edge; content area width reduced accordingly.

## ParamScreen

**File:** `flint/ui/screens/param_screen.py`

```python
class ParamScreen(FormScreenBase):
    def __init__(self, title, params, args_order=None, binary=""):
        rows = [_paramdef_to_formrow(p) for p in params]
        super().__init__(title, rows, button_label="RUN")
        self._args_order = args_order or []
        self._binary = binary

    def on_key(self, key: str) -> str | None:
        result = super().on_key(key)
        if result == "SUBMIT":
            return "RUN"   # preserve ShellTool contract
        return result

    def build_argv(self) -> list[str]: ...   # unchanged
```

- `render()` is deleted — inherited from `FormScreenBase`
- `ParamDef` kept as `FormRow` alias
- `ShellTool` needs no changes
- `module_name` property stays

## HwSettingsBase

**File:** `flint/ui/hw_settings_base.py`

```python
class HwSettingsBase(FormScreenBase):
    def __init__(self):
        super().__init__("", [], button_label="SAVE")

    def init(self, ctx):
        # Load hw config, build rows, call self._set_rows(rows)
        # Title set to f"{self.category.upper()} SETTINGS"

    def on_key(self, ctx, key: str) -> str | None:
        result = super().on_key(key)
        if result == "SUBMIT":
            self._save(ctx)
            return "BACK"
        if result == "BACK":
            return "BACK"
        # Re-build rows when Source value changes
        if self.values.get("source") != self._last_source:
            self._last_source = self.values["source"]
            self._set_rows(self._build_rows())
        return None

    def render(self, draw, img, theme=None):
        super().render(draw, img, theme)
        self._draw_source_badge(draw, img)   # overlays header area

    def _build_rows(self) -> list[FormRow]: ...
    def _save(self, ctx) -> None: ...        # unchanged logic
```

- `SelectField` import removed — Source row is `FormRow(type="enum")`
- `_focus_idx`, `_scroll_offset` removed — managed by `FormScreenBase`
- Four thin settings tools (`GpsSettings`, `IrSettings`, `NfcSettings`, `LoraSettings`) need no changes

## FindMyBeaconTool

**File:** `tools/ble/findmy_beacon.py`

```python
class FindMyBeaconTool(FormScreenBase):
    def __init__(self):
        rows = [
            FormRow("tag_type", "TAG TYPE", "enum", _TAG_APPLE, choices=_TAG_TYPES),
            FormRow("interval", "INTERVAL",  "enum", 2,        choices=["1s","2s","5s","10s"]),
            FormRow("tx_power", "TX POWER",  "enum", "+0 dBm", choices=[...]),
            FormRow("mac",      "MAC",        "readonly", "GENERATING..."),
        ]
        super().__init__("FINDMY BEACON", rows, button_label=None)

    def _key_hints(self):
        return [("TAB", "Toggle"), ("◄►", "Change"), ("▲▼", "Move"), ("BACK", "Exit")]

    def on_key(self, ctx, key: str) -> str | None:
        if key in ("TAB", "KEY1"):
            self._toggle_beacon()
            return None
        if key in ("LEFT", "RIGHT") and self.at_row("mac"):
            self._regen_key()
            return None
        return super().on_key(key)

    def render(self, draw, img, theme=None):
        super().render(draw, img, theme)
        self._draw_status_badge(draw, img)   # ACTIVE / IDLE overlay

    # Threading, key generation, beacon toggle — unchanged
```

- `_HEADER_H`, hardcoded `BG_SECONDARY`/`BG_ELEVATED` constants removed
- `init()` / `deinit()` tool contract unchanged

## Testing

- `tests/test_form_screen_base.py` — new:
  - Navigation: UP/DOWN moves index, wraps correctly
  - `"SUBMIT"` returned when button row activated
  - `"BACK"` returned on BACK key
  - `_set_rows()` resets focus and scroll
  - `readonly` row: LEFT/RIGHT does not change value
  - `button_label=None`: no button row, navigation stays within data rows
- Existing `ParamScreen`, `HwSettingsBase`, `FindMyBeaconTool` tests stay green

## Skill updates

### `ui-review` skill
- New violation: tool `render()` draws key-value rows without using `FormScreenBase`
- New violation: hardcoded `"[OK] RUN"` or `"[  SAVE  ]"` strings in `render()`
- New violation: direct `render_key_hints()` call inside a `FormScreenBase` subclass
- Add `readonly` to FormRow type table

### `ui-implementation` skill
- Add `FormScreenBase` to screen type selection guide: "use when tool needs a configurable form with key-value rows"
- Add example: extend `FormScreenBase`, declare `FormRow` list, override `_key_hints()`
- Add note: `button_label=None` when action is triggered by key hint, not submit

## GitHub issue (to create after implementation)

**Title:** Migrate remaining tools with custom form layouts to FormScreenBase  
**Body:** Audit all tools in `tools/wifi/`, `tools/net/`, `tools/system/` for custom `render()` methods that draw key-value rows. Migrate each to extend or delegate `FormScreenBase`.
