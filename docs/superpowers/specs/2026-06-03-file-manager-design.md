# File Manager — Design Spec

**Date:** 2026-06-03  
**Status:** Approved  
**Location:** `tools/system/file_manager.py`

---

## Overview

A file manager tool for `tools/system/` that reuses the existing `FileBrowserScreen` as its navigation base. It adds file operations (rename, move, delete, details, text edit) via an action sub-menu triggered by `OK` on files, `LONG_OK` or `KEY1` on any item. Long press support requires a one-time infrastructure addition to the input layer.

---

## Scope

### In scope
- Navigate filesystem starting at `Path.home()`
- Actions on files: Open/Edit, Rename, Move, Details, Delete
- Actions on directories: Rename, Move, Details, Delete
- Long press (`LONG_OK`) on any item opens action sub-menu
- `KEY1` as immediate shortcut to action sub-menu
- `OK` on directory navigates into it (unchanged behaviour)
- `OK` on file opens action sub-menu
- Text file viewer/editor with keyboard-aware input (`has_keyboard`)
- File details: size, MD5, mtime, ctime
- Error feedback via `draw_alert`

### Out of scope
- Long press on keys other than `OK`
- Cross-device move (explicit error shown)
- Directory creation / copy
- Multi-select
- Search / filter

---

## Architecture

### 1. Input layer — Long Press infrastructure

**Files:** `flint/input/evdev_input.py`, `flint/input/keyboard_input.py`

`_LONG_PRESS_KEYS = {"OK"}` — constant listing keys eligible for long press.  
Threshold: **500 ms**.  
Event emitted: `"LONG_OK"` (string, same contract as all other keys).

**evdev:** capture `event.value == 0` (key-up). Record `{keycode: press_time}` on key-down. On key-up, if delta ≥ 500ms and key is in `_LONG_PRESS_KEYS`, emit `LONG_OK` instead of the normal key. Key-up for other keys is discarded.

**pygame:** same logic using `pygame.KEYUP`. Store `{key: press_time}` on `KEYDOWN`, emit `LONG_OK` on `KEYUP` if delta ≥ 500ms.

No existing tool `on_key` handlers are modified — `LONG_OK` is silently ignored by any handler that does not explicitly handle it.

### 2. `FileBrowserScreen` extensions

**File:** `flint/ui/screens/file_browser_screen.py`

Three additive changes, no breaking API changes:

| Addition | Description |
|---|---|
| `focused_entry` property | Returns the currently focused `_Entry` or `None` if list is empty. |
| `KEY1` always forwarded | Previously only active in `mode="dir"`. Now always returns `"KEY1"` to the caller regardless of mode. |
| `LONG_OK` forwarded | Returns `"ACTION"` to the caller instead of being consumed internally. `KEY1` also returns `"ACTION"` (unified signal — tool does not need to distinguish the two). |

`render`, breadcrumb, scroll, and entry loading are unchanged.

### 3. `FileManagerTool`

**File:** `tools/system/file_manager.py`

Thin wrapper that owns state transitions and mounts modals/editor on top of `FileBrowserScreen`. Uses an internal `_State` enum — no separate screen classes per state.

```python
class _State(Enum):
    BROWSE = auto()
    ACTION_MENU = auto()
    RENAME = auto()
    MOVE = auto()
    DETAILS = auto()
    EDITOR = auto()
```

---

## State Machine

```
BROWSE ──OK(file)──────────► ACTION_MENU
       ──ACTION (LONG_OK/KEY1)─► ACTION_MENU
       ──OK(dir)────────────► (navigate into dir, stay BROWSE)
       ──BACK───────────────► "BACK" (exit to shell)

ACTION_MENU ──OK────────────► RENAME | MOVE | DETAILS | EDITOR
            ──BACK───────────► BROWSE

RENAME ──OK──────────────────► (rename) → BROWSE
       ──BACK────────────────► BROWSE

MOVE ──KEY1──────────────────► (move) → BROWSE
     ──BACK────────────────── ► BROWSE

DETAILS ──BACK───────────────► BROWSE

EDITOR ──KEY1────────────────► (save) → BROWSE
       ──BACK (no changes)───► BROWSE
       ──BACK (dirty)─────── ► Modal("Unsaved changes. Discard?") → BROWSE
```

---

## Screens / Layout

### BROWSE
Identical to current `FileBrowserScreen` render.  
Key hints: `▲▼ Scroll | OK Open | KEY1 Actions | BACK Back`

### ACTION_MENU
Centered overlay (same visual style as `Modal`). Vertical list of actions, focused item highlighted.

Actions by item type:

| Item type | Actions |
|---|---|
| File | Open/Edit, Rename, Move, Details, Delete |
| Directory | Rename, Move, Details, Delete |

Key hints: `▲▼ Select | OK Confirm | BACK Cancel`

### RENAME
Modal with title "RENAME", current name pre-filled in `StringEditor`.  
Key hints: `◄► Cursor | ▲▼ Char | OK Save | BACK Cancel`  
When `has_keyboard=True`: direct character input via `StringEditor` printable-key path.

### MOVE
Full-screen `FileBrowserScreen` in `mode="dir"`.  
Header: `MOVE: <filename>`.  
Key hints: `▲▼ Scroll | OK Enter | KEY1 Move here | BACK Cancel`

### DETAILS
Read-only card layout using `StatsGrid` (2×2):

```
┌─ DETAILS ────────────────────────┐
│ filename.txt                     │
├───────────────┬──────────────────┤
│ SIZE   1.2 KB │ MODIFIED Jan 01  │
│ MD5    a3f4…  │ CREATED  Dec 31  │
└───────────────┴──────────────────┘
```

MD5 is computed in a background thread. Shows "Computing…" until ready.  
Key hints: `BACK Back`

### EDITOR
Header: `<filename>  [modified]` (indicator shown only when dirty).  
Numbered lines, focused line highlighted.  
When `StringEditor` is active on a line, that line becomes an inline edit field.

Key hints (navigating): `▲▼ Line | OK Edit | KEY1 Save | BACK Cancel`  
Key hints (editing): `◄► Cursor | ▲▼ Char | OK Confirm | BACK Cancel`

---

## File Operations

| Operation | Implementation | Error cases |
|---|---|---|
| Rename | `Path.rename(parent / new_name)` | Empty name; name already exists; `OSError` |
| Move | `Path.rename(dest / name)` | Cross-device (`errno.EXDEV` → "Cannot move across devices"); `OSError` |
| Delete file | `Path.unlink()` after Modal confirm | `OSError` |
| Delete dir | `Path.rmdir()` after Modal confirm | Not empty → "Directory not empty"; `OSError` |
| Save (editor) | `Path.write_text("\n".join(lines))` | `OSError` |

All errors are displayed via `draw_alert(variant="error")` at the top of the screen. The tool returns to BROWSE after any key press following an error display (no auto-dismiss timer — simpler and more predictable on hardware).

---

## Editor Details

- Lines loaded in a background thread; shows "Loading…" until ready.
- Hard limit: **500 lines**. If exceeded, header shows `[truncated]` warning.
- Binary detection: if first 512 bytes contain `\x00`, show error "Binary file — cannot edit" and stay in DETAILS state instead of entering EDITOR.
- `has_keyboard=True`: direct character insertion via printable key path of `StringEditor`.
- `has_keyboard=False`: UP/DOWN cycles characters, LEFT/RIGHT moves cursor (existing `StringEditor` behaviour).
- Unsaved-changes guard: `Modal("Unsaved changes. Discard?")` on BACK when dirty.

---

## Threading Model

Follows the project's established pattern:

- **Main thread:** `on_key` → state transitions, `render` → draw
- **Background threads:**
  - MD5 computation (DETAILS state): result posted to `_md5_value: str | None`, guarded by `_md5_ready: bool`
  - File load (EDITOR state): lines posted to `_lines: list[str]`, guarded by `_lines_ready: bool`

No HAL calls. All operations use stdlib `pathlib` and `hashlib`.

---

## Testing

- Unit tests for long press timing in `tests/test_input_long_press.py` (mock clock, no real hardware).
- `FileBrowserScreen` extension tests added to `tests/test_file_browser_screen.py`.
- `FileManagerTool` tests in `tests/test_file_manager.py`:
  - State transitions (BROWSE → ACTION_MENU → RENAME etc.)
  - Rename happy path and error paths
  - Move happy path and cross-device error
  - Delete file and non-empty directory guard
  - Editor: binary detection, 500-line truncation, dirty-guard modal
  - Details: MD5 "Computing…" → value transition

All tests use `FLINT_MOCK_HAL=1`. No filesystem writes in tests — use `tmp_path` (pytest fixture).
