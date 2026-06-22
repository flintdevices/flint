# F1 Help System — Design Spec

**Date:** 2026-06-22  
**Status:** Approved  

---

## Overview

Every tool in flint will expose contextual help via a dedicated key. **F1 is universally reserved for help** — no tool may use F1 for any other purpose. Pressing F1 opens a scrollable `InfoPanel` overlay with a description of the tool and a mini how-to. BACK closes the panel.

The home screen already has a help panel (currently on TAB); this feature migrates it to F1 and extends the pattern to all tools.

---

## Architecture

```
FlintTool protocol     →  +help_text: str | None
                          +help_painter: Painter | None

InfoPanel (pixie)      →  +scroll offset (UP/DOWN, ▲▼ indicators)

ToolScreen (flint/ui)  →  intercepts F1, opens InfoPanel before tool sees the key

ADR-0012               →  F1 promoted to "Help (reserved)" — priority 4
ADR-0014 (new)         →  documents full help contract
```

### F1 flow

1. `ToolScreen.on_key("F1")` checks if the tool has `help_painter` or `help_text`.
2. If neither → F1 is silently consumed (tool without help does not break).
3. If either → opens `InfoPanel` with scroll; while the panel is active, `ToolScreen` routes UP/DOWN/BACK to the panel and blocks all other keys from reaching the tool.
4. BACK closes the panel; next F1 reopens it.

The tool never sees F1 in its own `on_key`.

---

## Section 1: InfoPanel scroll

**File:** `pixie/widgets/info_panel.py`

### Painter signature (updated)

```python
Painter = Callable[[RenderTarget, Image, Rect], int | None]
#                                                ^^^^^^^^^^
#                                                total content height (enables scroll)
```

Painters that return `None` behave as today (no scroll). Existing painters remain compatible.

### Scroll mechanics

- `InfoPanel` gains `_scroll_offset: int = 0`.
- `on_key("UP")` / `on_key("DOWN")` adjust offset by `TEXT_SIZE["sm"] + 2` (one line).
- Content is rendered into a virtual canvas of `content_height`; `InfoPanel` pastes a window slice into the visible `rect`.
- Visual indicators: `▲` at top of panel when scrolled down, `▼` at bottom when more content is below.
- Offset is clamped to `[0, max(0, content_height - rect_height)]`.

---

## Section 2: FlintTool protocol additions

**File:** `flint/core/tool.py`

```python
help_text: str | None = None        # plain text, # prefix = heading
help_painter: Painter | None = None # rich override, same type as InfoPanel
```

Both optional, default `None`. Existing tools continue working without changes.

### `help_text` format

```python
help_text = """\
# NFC Scan
Reads NFC tags (ISO 14443-A/B, FeliCa).

# Controls
OK / TAB  Start scan
BACK      Exit
"""
```

- Lines starting with `#` → rendered in `accent` color as headings.
- All other lines → rendered in `muted`.
- Scroll is automatic when content exceeds panel height.

### `help_painter`

Used for rich help (custom layout, images, dynamic content). Same signature as `InfoPanel.Painter`. When present, takes precedence over `help_text`.

A tool may define both: `help_painter` for the rich view, `help_text` as documentation-level fallback (not shown at runtime if `help_painter` is present).

---

## Section 3: ToolScreen changes

**File:** `flint/ui/tool_screen.py`

```python
def on_key(self, key: str) -> bool:
    # active panel: route UP/DOWN/BACK to panel only
    if self._help_panel and self._help_panel.active:
        self._help_panel.on_key(key)
        return True

    # F1 always intercepted before the tool
    if key == "F1":
        painter = getattr(self._tool, "help_painter", None)
        text = getattr(self._tool, "help_text", None)
        if painter or text:
            self._help_panel = InfoPanel(
                title=self._tool.name.upper(),
                painter=painter or self._make_text_painter(text),
            )
        return True  # always consume F1

    # all other keys reach the tool normally
    ...
```

`_make_text_painter(text: str) -> Painter` is a private method of `ToolScreen`. It:
- Wraps text into lines respecting the rect width.
- Renders headings (`#` prefix) in `accent`, body in `muted`.
- Returns total content height to enable scroll.

---

## Section 4: Migrations

### home.py (TAB → F1 for help)

| Before | After |
|--------|-------|
| `if key == "TAB": self._help_panel = InfoPanel(...)` | removed from `on_key` |
| painter inline in `on_key` | moved to `def help_painter(self, draw, img, rect)` |
| key hint: `("TAB", "Help")` | key hint: `("F1", "Help")` |

### Tools with conflicting KEY1/F1 usage

All cases where KEY1 is used alongside TAB or OK for the same action — KEY1 is removed since TAB/OK already cover the action:

| Tool | Current KEY1 use | Resolution |
|------|-----------------|------------|
| `lora_radio` | KEY1 = RX (same as TAB) | remove KEY1 |
| `nfc_scan` | KEY1 = Start scan (same as OK/TAB) | remove KEY1 |
| `findmy_beacon` | KEY1 = toggle (same as OK/TAB) | remove KEY1 |
| `tvbgone` | KEY1 = toggle (same as OK/TAB) | remove KEY1 |
| `rf_scan` | KEY1 = Re-scan (same as TAB) | remove KEY1 |
| `anomaly_detector` | KEY1 = Train (same as TAB) | remove KEY1 |
| `cctv_scanner` | KEY1 = Mode (same as TAB) | remove KEY1 |
| `nrf24_mousejack` | verify KEY1 usage | verify and remove if redundant |

No functional regression: in all cases the action remains reachable via TAB or OK.

### All tools: add `help_text`

Every tool under `tools/` must define `help_text` with at minimum:
- A `# <Tool Name>` heading with a one-line description.
- A `# Controls` section listing all active key bindings.

ShellTools also define `help_text` in the Python class (not from YAML).

---

## Section 5: Documentation and artefact updates

| Artefact | Change |
|----------|--------|
| `adr/architecture/0012-action-key-priority-order.md` | F1 = "Help (reserved)" in priority table |
| `adr/architecture/0014-f1-help-standard.md` (new) | Full contract: `help_text`, `help_painter`, scroll behaviour, F1 universal rule |
| `tools/CLAUDE.md` | Add "Help (mandatory)" section with `help_text` example and F1 rule |
| `docs/tool-development.md` | Add step 3.5: write `help_text` |
| `docs/design-system.md` | Document the help panel as a standard component |
| Skill `ui-implementation` | Add F1=help to new-tool checklist |
| Skill `tool-logic-review` | Add check: tool has `help_text`? F1 not in conflict? |

---

## Out of scope

- CI enforcement that every tool has `help_text` (future issue).
- i18n / localisation of help content.
- Help for pixie screens that are not wrapped by `ToolScreen` (e.g. `ListMenuScreen`).
