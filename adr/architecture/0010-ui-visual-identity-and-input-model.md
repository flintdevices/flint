# ADR-0010

Title: ~~UI visual identity refresh and input-agnostic navigation model~~
Status: Superseded by [ADR-0020](0020-typography-minimum-size-and-row-height-decoupling.md) on the font decision — Born2bSportyV2/haxrcorp4089 bitmap fonts were never adopted; JetBrains Mono TTF is the settled font stack instead. The non-font proposals below (status bar, breadcrumb, `DetailScreen`, `SoftKeyBar`, `VirtualKeyboardScreen`, the `ListItem` model with `is_section`/`value_color`) were implemented in the codebase without ever promoting this record to Accepted — treat those as shipped, not as open proposals of this ADR.
Category: Architecture
Tags: [ui, fonts, status-bar, navigation, input, flipper, cardputer, design-system, widgets, layout]
Keywords: font, born2bsporty, haxrcorp, bold, status-bar, battery-icon, breadcrumb, soft-keys, tab-bar, input-agnostic, d-pad, keyboard, virtual-keyboard, slider, two-column, detail-view, icon-row, section-header, modal-sprite, scan-counter, inline-status
Summary: Adopt Born2bSportyV2 (display) + haxrcorp4089 (body) + bold variant fonts; enrich the status bar; add breadcrumb, bold-selection, icon rows, inline status badges, section headers, two-column detail layout, progress slider in form rows, virtual keyboard screen, modal with sprite, and live scan counter to pixie — all input-agnostic for Cardputer and Flipper One.
Related: ADR-0003, ADR-0009, ADR-0020
Date: 2026-06-19

---

## Context

The current pixie UI was designed with the M5Stack Cardputer in mind: it has a full physical keyboard, so footer hints like `[OK] Run  [BACK] Cancel` are reasonable. Two issues have emerged:

1. **Flipper One port is on the roadmap.** The Flipper One has no keyboard — only a 5-button D-pad (UP / DOWN / LEFT / RIGHT / OK) plus BACK. Any UI that exposes keyboard shortcuts, text-entry hints, or breadcrumb navigation tied to key labels will be broken or confusing on that device.

2. **Visual identity gap and missing UI primitives vs reference firmware.** Screenshots from FlipCtl (Flipper One) and comparable hacker-device firmware show a richer chrome and higher information density than what pixie currently provides:
   - Pixel-art bitmap fonts (Born2bSportyV2 for display/headers, haxrcorp4089 for body) with a **bold variant** — item selection is expressed via bold weight, not background fill
   - Status bar carrying connectivity glyphs (signal + network type) and a battery level icon
   - Breadcrumb trail in the tool header (`> Network > Wi-Fi`)
   - List rows with an **inline icon** per item and a **secondary value** aligned right on the same row (e.g. a status count or current value)
   - **Inline status coloring** on secondary values — per-item color overrides (success / warning / error / muted)
   - **Section header rows** as non-selectable group separators within lists (bold label, no highlight, skipped by D-pad)
   - **Two-column detail view** — label/value pairs laid out in two balanced columns for compact structured-data screens (device info, scan results, protocol details)
   - **Live status counter in the header** — arbitrary short string rendered in the header strip during active operations, without embedding it in the title
   - **Progress slider** as a first-class form row type, rendered as a filled bar with percentage label (e.g. Volume)
   - **Virtual keyboard screen** — full on-screen keyboard navigable via D-pad, supporting shift, numbers, and symbol layers
   - **Modal with sprite** — confirmation overlay that can embed a small bitmap illustration alongside the message text
   - Footer actions as **tab-style soft-key buttons**, not inline text hints

Both problems must be solved together: adding visual richness while baking in keyboard-independence from the start avoids a second round of breaking changes when the Flipper One port begins.

## Decision

### 1. Fonts

Add three TTF assets to `flint/assets/fonts/`:
- `Born2bSportyV2.ttf` — display / header font (large titles, breadcrumb root)
- `haxrcorp4089.ttf` — body / menu / label font (all regular text)
- `haxrcorp4089_bold.ttf` (or equivalent bold variant) — bold weight for selected items, active section labels, and emphasized values

Extend `pixie/font.py` with two new slots and functions:
- `_display_ttf_path` / `load_display_font(size)` — Born2bSportyV2
- `_bold_ttf_path` / `load_bold_font(size)` — bold variant

`configure()` gains `display_ttf` and `bold_ttf` parameters. All existing `load_font()` call sites remain unchanged (haxrcorp4089 regular).

**Selection model change:** list items and form rows express the selected state via `load_bold_font()` for the label and value text, rather than (or in addition to) a background fill. This matches reference firmware behavior where bold weight is the primary selection indicator.

### 2. Status bar

`pixie/status_bar.py` gains two optional inputs:
- `connectivity: list[str]` — ordered list of glyph IDs (e.g. `["wifi", "5g"]`) rendered left of the battery
- `battery_style: Literal["text", "icon"]` — when `"icon"`, the battery percentage is rendered as a filled rectangle glyph instead of plain `"69%"` text

The default remains `battery_style="text"` and `connectivity=[]` so existing callers are unaffected.

Battery icon glyph is drawn inline using Font Awesome (`fa-solid-900.ttf`, already present). Connectivity glyphs reuse the same icon font.

### 3. Tool header breadcrumb

`pixie/primitives.py:draw_tool_header` gains an optional `breadcrumb: list[str] | None = None` parameter. When provided, the header renders a compact trail: `> Network > Wi-Fi` in the display font at a smaller size, left-aligned, with the title truncated or omitted if the trail is long enough. When `None`, behaviour is identical to today.

`ToolScreen` in `flint/ui/` passes `ctx.nav_stack.breadcrumb()` (new method, returns `list[str]`) to the header on each render call.

### 4. Enhanced list row model

`ListMenuScreen` rows are extended from a plain `(label, icon)` pair to a richer `ListItem` dataclass that captures all recurring patterns seen in hacker-device firmware:

```python
@dataclass
class ListItem:
    label: str
    icon: str | None = None           # Font Awesome glyph character; None = no icon column
    value: str | None = None          # right-aligned secondary text on the same row
    value_color: tuple | None = None  # per-item color override for value (success/error/muted/accent)
    is_section: bool = False          # non-selectable group separator row
    bold: bool = False                # force bold label regardless of selection state
```

This single model covers: plain menu items, items with type icons, items with status values, items with colored status values, and section group headers — without subclassing.

Rendering contract:
- **Selected row**: label and value rendered with `load_bold_font()`; background fill is an optional secondary cue controlled by the theme
- **Section row** (`is_section=True`): rendered with `load_bold_font()` in `theme.muted`; skipped by UP/DOWN navigation; no highlight ever
- **Icon column**: present only when at least one item in the list has a non-`None` icon; all rows in that list reserve the icon column width for alignment
- **Value column**: right-aligned within the row, clipped with `…` if it exceeds `value_max_w` (theme token); rendered in `value_color` when set, else `theme.muted` for unselected / `theme.fg` for selected

### 5. Two-column detail view

New pixie screen `DetailScreen` (in `pixie/screens/detail_screen.py`) for structured data that has more fields than fit in a single column but does not need scrollable rows (device info, protocol headers, scan summaries, radio presets, etc.):

```python
@dataclass
class DetailField:
    label: str
    value: str
    color: tuple | None = None   # value color override; None → theme.fg

class DetailScreen:
    def __init__(
        self,
        title: str,
        fields: list[DetailField],
        breadcrumb: list[str] | None = None,
        soft_keys: list[SoftKey] | None = None,
    ) -> None: ...
    def render(self, draw, img, theme) -> None: ...
    def on_key(self, key: str) -> str | None: ...
```

Layout contract:
- Fields flow left column top-to-bottom, then right column; no explicit column assignment by caller
- Label rendered in `theme.muted` at `font_size_xs`; value rendered in `theme.fg` (or `color`) at `font_size_sm` — different sizes on the same row establish hierarchy without bold
- Each field occupies one `_ROW_H` row; no per-field scrolling (caller trims to fit)
- Header uses `draw_tool_header` with breadcrumb; footer uses `SoftKeyBar`
- If `soft_keys` is `None`, a single "Close" (`"BACK"`) key is shown

### 6. Progress slider form row and loading value state

`FormRow` gains `type = "range"` with `min`, `max` already present. When `type == "range"`, `FormScreenBase` renders a filled bar instead of a value box:

```
Volume  [████████░░░░]  50%
```

Bar width proportional to `(value - min) / (max - min)`. LEFT/RIGHT adjust by step (default 1, overridable via `step` field on `FormRow`). The percentage label is rendered right of the bar.

Additionally, `FormRow` gains a `loading: bool = False` flag. When `True`, the value column renders an animated ellipsis (`Updating...`) in `theme.muted` and LEFT/RIGHT have no effect. This covers the common pattern where a form field is populated asynchronously (e.g. fetching current radio station metadata, querying device state). The tool sets `loading=False` and calls `set_value()` once the async result arrives.

### 7. Live status annotation in header

`draw_tool_header` gains an optional `status_text: str | None = None` parameter. When set, a short string is rendered right-aligned inside the header strip, in `theme.accent` at `font_size_xs`:

```
TOOL NAME                      3 items found
```

The string is entirely caller-controlled — it may be a count, a state label, a progress description, or any compact annotation. This separates the static tool title (left) from dynamic runtime state (right) without requiring the caller to rebuild the title string on each frame.

Existing callers pass `status_text=None` (default) and are unaffected.

### 8. Virtual keyboard screen

New pixie screen `VirtualKeyboardScreen` (in `pixie/screens/virtual_keyboard_screen.py`):

```python
class VirtualKeyboardScreen:
    def __init__(self, initial: str = "", title: str = "", on_done: Callable[[str], None] = ...) -> None: ...
    def render(self, draw, img, theme) -> None: ...
    def on_key(self, key: str) -> str | None: ...
```

Layout:
- Top strip: text field showing current value with blinking cursor
- Keyboard area: rows of character keys in a grid, navigable via D-pad
- Bottom row: `[Cancel]` and `[Done]` as SoftKeyBar slots
- Three layers: lowercase, uppercase (SHIFT), numbers/symbols (123)
- Focused key rendered with border highlight; OK inserts character; BACK deletes last char

`FormScreenBase` pushes `VirtualKeyboardScreen` onto the NavStack when OK is pressed on a `type="string"` row, replacing the inline `StringEditor` widget. On Cardputer, physical typing is still accepted via key events passed through, but the virtual keyboard is also present.

### 9. Modal with sprite

`Modal` widget gains an optional `sprite: Image.Image | None = None` parameter. When set, the sprite is pasted into the left half of the modal box (scaled to fit, no anti-aliasing), and message text is reflowed into the right half. When `None`, behavior is identical to today (full-width text).

### 10. Input-agnostic soft-key bar

The footer area is redesigned from a text hints strip (`[OK] Run`) into a **soft-key tab bar** — a row of labelled action buttons, each occupying an equal-width slot:

```
┌──────────┬──────────┬──────────┐
│  Close   │  Adjust  │  Start   │
└──────────┴──────────┴──────────┘
```

Rules:
- Up to 4 slots per screen. Overflow is silently truncated.
- The **focused slot** is distinguished by fill or border, not by a key label.
- On Cardputer, slots map to function keys KEY1–KEY4 (left to right). On Flipper One, LEFT/RIGHT navigates slots; OK activates.
- Screens never hard-code `[OK]` or `[BACK]` labels — these are device-specific and injected by the platform adapter in `flint/ui/`.
- `pixie/key_hints.py` is kept for backward compatibility but deprecated; new screens use `pixie/soft_keys.py` (new module).

`SoftKeyBar` is a new pixie widget:
```python
@dataclass
class SoftKey:
    label: str
    action: str          # semantic name returned by on_key(); e.g. "RUN", "CANCEL"
    enabled: bool = True

class SoftKeyBar:
    def __init__(self, keys: list[SoftKey]) -> None: ...
    def on_key(self, key: str) -> str | None: ...   # returns action or None
    def render(self, draw, img, theme) -> None: ...
```

`FormScreenBase`, `ListMenuScreen`, and `OutputScreen` are migrated to `SoftKeyBar` in the same PR that introduces the widget.

### 11. Input capabilities contract

`DeviceCapabilities` (already in `flint/hal/capabilities.py`) gains:
- `has_dpad: bool` — True on Flipper One, False on Cardputer (which has arrow keys but they are keyboard keys, not a dedicated joystick)
- `soft_key_count: int` — number of physical function-key buttons (4 on Cardputer, 0 on Flipper One)

`SoftKeyBar` reads these from `theme.capabilities` (passed through the theme provider) to decide whether to render tab borders (Flipper One style) or bracketed labels (Cardputer style) — same widget, different rendering branch.

## Consequences

**Positive:**
- UI is visually consistent with the hacker-device aesthetic shown in reference firmware.
- All screens work on both Cardputer and Flipper One without per-screen branching.
- Font swap is isolated to `pixie/font.py`; no screen code changes for existing tools.
- `key_hints.py` stays — no forced migration of existing tools.
- Bold-as-selection is more readable at small sizes than background fill on low-contrast displays.
- `VirtualKeyboardScreen` unblocks text entry on Flipper One (no physical keyboard).
- `DetailScreen` and enhanced `ListItem` eliminate one-off layout code in tools.

**Negative:**
- Three TTF font files (~50–100 KB each) increase the asset bundle.
- `SoftKeyBar` adds a focused-slot navigation concept that migrated screens must handle.
- `VirtualKeyboardScreen` adds NavStack push/pop for text entry; tools using `FormScreenBase` get this automatically, but custom screens must adopt it manually.
- Born2bSportyV2 and haxrcorp4089 are freeware "personal use" — verify license before merge.

**Follow-ups:**
- Verify font licenses; add `LICENSES/` entries.
- `NavStack.breadcrumb()` implementation needed.
- Flipper One HAL target must set `has_dpad=True`, `soft_key_count=0`.
- `key_hints.py` removal scheduled after all existing tools migrate to `SoftKeyBar`.
- `StringEditor` widget deprecated once `VirtualKeyboardScreen` is wired into `FormScreenBase`.
- `StatsGrid` / `StatCard` remain unchanged; they compose with `DetailScreen` for structured host-info views.

## Alternatives Considered

**A. Keep `key_hints.py`, add Flipper One key mapping on top.**
Rejected: the hint strip is fundamentally tied to labelled keys. On Flipper One there are no labels to show; the strip would be empty or misleading. Designing for the lowest common denominator now is cheaper than retrofitting later.

**B. One font only (haxrcorp4089 for everything).**
Rejected: reference firmware consistently uses a larger display font for headers and a smaller body font for content. Using one font forces either oversized body text or undersized headers; the two-font model matches the visual hierarchy without custom sizes.

**C. Render soft keys as an overlay pushed by AppShell, not owned by each screen.**
Rejected: screens have different action sets (Run/Cancel vs Close/Adjust/Start). AppShell would need to query the active screen for its action list anyway, which is the same coupling in the opposite direction. Owning a `SoftKeyBar` in the screen is simpler and consistent with how `FormScreenBase` already owns its form rows.

**D. Use background-fill only for selection (no bold font).**
Rejected: background fill on small bitmap fonts at the display resolution (320×170) produces low contrast on mid-tone backgrounds and is invisible on e-paper or high-ambient-light screens. Bold weight is the primary selection signal in all reference firmware; fill can be layered on top as an optional secondary cue.

**E. Inline `StringEditor` widget for virtual keyboard on Flipper One.**
Rejected: `StringEditor` drives character-by-character input via LEFT/RIGHT cycling, which requires many key presses per character with no keyboard. A dedicated `VirtualKeyboardScreen` with a D-pad-navigable key grid is the standard pattern on joystick-only devices and matches the reference firmware behavior exactly.

**F. `DetailScreen` as a generic two-column table instead of a named screen.**
Rejected: generic tables (`ScrollableTable`) already exist and handle arbitrary rows. `DetailScreen` is a semantic screen type — fixed two-column label/value grid, no scrolling header, breadcrumb-aware, with a SoftKeyBar. Naming it separately makes the distinction explicit and prevents misuse of `ScrollableTable` for structured host-info views.
