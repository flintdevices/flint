# Home Screen — Design Spec

**Date:** 2026-06-20  
**Status:** Approved

---

## Overview

A persistent home screen for flint, inspired by the flipctl/flipperone home screen pattern.
Displays clock, mascot, speech bubble (notification channel), and D-pad shortcut hints.
Pressing directional keys launches configured tools instantly; OK opens the tool menu.

---

## Layout (320×170)

```
┌──────────────────────────────────────────┐  ← 0px
│ flint            Sex 20 Jun      🔋 85% │  ← status bar 14px
├──────────────────────────────────────────┤
│                                          │
│               13:37                      │  ← clock ~36px, accent color
│                                          │
│   [mascot 48×48]  ┌─────────────────┐   │
│                   │ Notification... │   │  ← speech bubble
│                   └─────────────────┘   │
│                                          │
│          ▲ Settings                      │
│  ◄ Gotchi    ► Sysmon   (muted color)   │
│          ▼ Files                         │
│                                          │
├──────────────────────────────────────────┤  ← 157px
│ [OK] Menu   [TAB] Help                  │  ← key hints 13px
└──────────────────────────────────────────┘  ← 170px
```

The mascot sits left-of-center; the speech bubble is to its right. The D-pad labels
form a cross below, centered on the screen.

---

## Components

### HomeTool (`tools/system/home.py`)

- `@flint_tool` with `hidden = True` — not listed in the tool menu.
- `id = "home"`, `category = "System"`.
- `init()`: loads mascot image once, resolves shortcut tool references from registry.
- `render()`: draws clock, mascot, bubble, D-pad labels, key hints.
- `on_key()`:
  - `UP/DOWN/LEFT/RIGHT` → push `ToolScreen` for the configured shortcut tool.
  - `OK` → return `("PUSH_HOME",)` sentinel that Shell interprets as "open menu" (or push the carousel/list menu screen directly via `ctx.nav`).
  - `TAB` → show `InfoPanel` help overlay.
  - `BACK` → no-op on the home (it's the root screen).

### Clock

- Rendered with `_default_font(36)`, color `t.accent`, centered horizontally.
- Updated every `render()` call via `time.strftime("%H:%M")`.
- Date line below in `t.muted`, font size xs.

### Mascot

- Source: `flint/assets/images/flint_mascot_pixeled.png` (849×486 RGBA).
- Loaded once in `init()`, thumbnail'd to 48×48 with `Image.LANCZOS`.
- Pasted via `img.paste(mascot, (x, y), mascot)` (RGBA mask).
- Position: left third of screen, vertically centered in the body area.

### Speech Bubble (`NotificationBus`)

- `flint/notifications.py` — module-level singleton, no class instantiation needed.
- API:
  ```python
  def post(source: str, message: str) -> None: ...
  def latest() -> str | None: ...
  def clear() -> None: ...
  ```
- Stores only the most recent message (not a queue — simpler, sufficient).
- `latest()` returns `None` when empty; home falls back to a random phrase from a
  hardcoded pool: `["Ready to hack!", "Stay stealthy.", "All systems go."]`.
- CodeGotchi calls `NotificationBus.post("codegotchi", "Thinking…")` when its state
  changes. No import of `home` or any circular dependency.
- Bubble is rendered as a rounded rectangle with a left-pointing tail, text inside.
- Max ~28 chars visible; longer messages are truncated with `…`.

### D-pad Shortcut Labels

- Four labels in cross formation, color `t.muted`, font xs.
- Content: `f"▲ {tool.name}"` etc., resolved from the configured `tool_id`.
- If a shortcut tool_id is missing from registry, label shows `"—"` and key press is no-op.

### InfoPanel widget (`pixie/widgets/info_panel.py`)

New widget, distinct from `Modal` (which is confirm/cancel only).

```python
class InfoPanel:
    def __init__(self, title: str, painter: Callable[[RenderTarget, Image, rect], None]) -> None: ...
    def on_key(self, key: str) -> bool: ...   # returns True when consumed; BACK deactivates
    def render(self, draw, img, theme=None) -> None: ...
    @property
    def active(self) -> bool: ...
```

- Draws a semi-transparent overlay box (uses `VOID` fill like `Modal`).
- Title bar with accent color.
- Body is handed to `painter` — a callback that receives `(draw, img, rect)` and draws
  whatever it wants inside the box. This keeps `InfoPanel` generic.
- Closes on `BACK`.
- `Modal` is **renamed** to `ConfirmModal` everywhere it is used; `Modal` becomes an
  alias for backwards compatibility during migration (deprecated, remove in next major).

The Help painter for the home draws a D-pad cross layout:

```
┌─────────────────────────────────┐
│ D-PAD SHORTCUTS                 │
├─────────────────────────────────┤
│          [ ▲ Settings ]         │
│  [◄ Gotchi]  (OK)  [Sysmon ►]  │
│          [ ▼ Files   ]          │
│                                 │
│         [BACK] Close            │
└─────────────────────────────────┘
```

---

## Prefs changes (`flint/core/prefs.py`)

New fields on `Prefs` dataclass:

```python
shortcut_up:    str = "settings"
shortcut_down:  str = "file_manager"
shortcut_left:  str = "codegotchi"
shortcut_right: str = "sysmon"
show_home:      bool = True
```

`PrefsStore.load()` reads these from JSON with the defaults above as fallback.
`PrefsStore.save()` serializes them with `asdict()` (already covers new fields automatically).

---

## Settings changes (`tools/system/settings.py`)

Four new `ListItem` rows — one per direction — each with `choices` built from
`registry.all()` tool names at settings `init()` time.

`on_change` callbacks update `self._shortcut_*` and persist on `BACK` (existing pattern).

---

## Shell integration (`flint/shell/shell.py`)

`Shell._build()` checks `prefs.show_home`:
- If `True`: push `HomeTool`'s `ToolScreen` first, then push the carousel/list on top.
  Wait — that would hide the home behind the menu. Instead: push only `HomeTool` as the
  root screen. The home's `OK` key uses `ctx.nav.push(menu_screen)` directly.
- `Shell._build()` constructs the home menu screen but does **not** push it; passes it
  to `HomeTool` at construction time so the home can push it on OK.

---

## NotificationBus usage contract

Any module may call:
```python
from flint.notifications import post as notify
notify("my_tool", "Something happened")
```

The home screen reads it passively. No subscription/callback model — pull-based, polling
on each `render()`. Keeps threading trivial (no locks needed for a single `str` assignment
in CPython).

---

## Files changed / created

| File | Action |
|------|--------|
| `flint/notifications.py` | Create — `NotificationBus` singleton |
| `tools/system/home.py` | Create — `HomeTool` |
| `pixie/widgets/info_panel.py` | Create — `InfoPanel` widget |
| `pixie/widgets/modal.py` | Rename class to `ConfirmModal`, keep `Modal` alias |
| `flint/core/prefs.py` | Add 5 new fields |
| `tools/system/settings.py` | Add 4 shortcut `ListItem` rows |
| `flint/shell/shell.py` | Push home as root when `prefs.show_home` |
| `pixie/__init__.py` | Export `InfoPanel` |
| `tests/test_home_tool.py` | Create — unit tests |
| `tests/test_notifications.py` | Create — unit tests |
| `tests/test_info_panel.py` | Create — unit tests |

---

## Out of scope

- Home screen animation (mascot idle frames) — deferred.
- Notification history / log — single latest message only.
- Push notifications from network events — caller's responsibility to post.
- `show_home` toggle exposed in Settings UI — can be added later.
