# App Exit Design

**Date:** 2026-06-15
**Status:** Approved

## Summary

Add two explicit ways to exit the application from the home screen:

1. **Long BACK** — hold ESC (emulator) or the back key (hardware) for 1 second while at the home screen.
2. **Exit menu item** — a dedicated "Exit" entry at the end of both `CarouselScreen` and `ListMenuScreen` home menus.

Both paths emit the signal string `"QUIT"` up through the nav stack, mirroring the existing `"BACK"` / `"RELOAD"` contract.

## Signal flow

```
keyboard/evdev → LONG_BACK key string
                   │
                   ▼
         CarouselScreen / ListMenuScreen (home, depth==1)
           on_key("LONG_BACK") → return "QUIT"
           on_select(exit_item) → return "QUIT"  (via sentinel)
                   │
                   ▼
         AppShell.on_key → propagates "QUIT" return to caller
                   │
                   ▼
         Shell.on_key → detects "QUIT" → calls self.exit()
```

## Changes

### 1. `flint/input/keyboard_input.py`

- Add `"BACK"` to `_LONG_PRESS_KEYS` (alongside `"OK"`).
- Set `_LONG_PRESS_THRESHOLD = 1.0` seconds for `BACK` specifically, keeping `OK` at 0.5 s.
  - Since both keys share the same threshold constant, introduce a `_LONG_PRESS_THRESHOLDS: dict[str, float]` map (`{"OK": 0.5, "BACK": 1.0}`) replacing the single constant.
- On key-up, emit `"LONG_BACK"` when threshold is exceeded.

### 2. `flint/input/evdev_input.py`

- Same threshold map approach for hardware key 1 (`"BACK"`).
- Emit `"LONG_BACK"` on release after 1 s hold.

### 3. `flint/ui/screens/carousel_screen.py`

- `CarouselScreen` accepts an optional `on_quit: Callable[[], None] | None = None` constructor parameter.
- When `on_quit` is provided, append a sentinel `CarouselItem(label="Exit", icon=<power icon FA>)` to the item list internally (not mutating the caller's list).
- `on_key("LONG_BACK")` → return `"QUIT"`.
- `on_key("OK")` on the exit sentinel → return `"QUIT"`.

### 4. `flint/ui/screens/list_menu_screen.py`

- Same pattern: optional `on_quit` param, appended Exit sentinel item.
- `on_key("LONG_BACK")` → return `"QUIT"`.
- `on_key("OK")` on exit index → return `"QUIT"`.

### 5. `flint/shell/shell.py`

- `_build_home_carousel` and `_build_home_list` pass `on_quit=lambda: None` (a truthy value that signals "show the item"). The actual exit is handled by the signal, not the callback — `on_quit` param is used only as a flag to render the exit item.
  - Simpler alternative: add a boolean `show_exit: bool = False` to both home builders and carousel/list constructors. This is cleaner than a callback that isn't actually called.
- `Shell.on_key` checks `result == "QUIT"` → `self.exit()`.

### 6. `flint/ui/app_shell.py`

- `AppShell.on_key` propagates `"QUIT"` to the caller (add `elif result == "QUIT": return "QUIT"`).

## Exit icon

FA6 Free Solid power icon: `chr(0xF011)` (`fa-power-off`).

## Key hints

- `CarouselScreen` home: add `("BACK 1s", "Exit")` hint.
- `ListMenuScreen` home: add `("BACK 1s", "Exit")` hint (replacing the current `"BACK"` → `"Exit"` which implies immediate exit — make it accurate).

The "Exit" item in the menu is self-explanatory; no additional hint needed for it.

## What is NOT changing

- `_LONG_PRESS_KEYS` / threshold changes affect only `BACK`; `OK` long-press (0.5 s) is unchanged.
- Non-home `CarouselScreen` / `ListMenuScreen` instances do not get the Exit item (`show_exit` defaults to `False`).
- No changes to `NavStack`, `ToolScreen`, `BootstrapScreen`, or any tool.

## Testing

- `test_keyboard_input.py`: `LONG_BACK` emitted after 1 s hold, not emitted at 0.9 s.
- `test_carousel_screen.py`: `LONG_BACK` → `"QUIT"`, OK on exit item → `"QUIT"`, normal items unaffected.
- `test_list_menu_screen.py`: same.
- `test_shell.py`: `Shell.on_key` with `"QUIT"` result → `shell._running == False`.
