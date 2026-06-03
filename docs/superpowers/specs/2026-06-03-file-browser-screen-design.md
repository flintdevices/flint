# FileBrowserScreen Design

Date: 2026-06-03

## Overview

A reusable navigation screen that allows users to browse the filesystem, enter subdirectories, and select a file or directory. First consumer is `JsRunnerTool`, which uses it to replace its hand-rolled script list.

## Architecture

**New file:** `flint/ui/screens/file_browser_screen.py`

`FileBrowserScreen` is a self-contained navigation unit pushed onto the nav stack by the calling tool. It manages all browse state internally and calls a callback when the user makes a selection.

### State

| Field | Type | Description |
|-------|------|-------------|
| `_root` | `Path` | Top-level boundary — user cannot navigate above this |
| `_cwd` | `Path` | Current directory being displayed |
| `_entries` | `list[_Entry]` | Loaded and sorted entries for `_cwd` |
| `_focus` | `FocusRing` | Cursor position in the current entry list |
| `_scroll` | `int` | Scroll offset for visible rows |
| `_error` | `str \| None` | Read error message, shown as alert |

### Internal `_Entry` dataclass

```python
@dataclass
class _Entry:
    name: str
    path: Path
    is_dir: bool
```

## Public API

```python
FileBrowserScreen(
    root: Path,                        # filesystem root boundary
    on_select: Callable[[Path], None], # called with selected path
    *,
    mode: str = "file",                # "file" | "dir"
    filter: str | None = None,         # extension filter, e.g. ".js" (mode="file" only)
    title: str = "FILES",              # header text
)
```

## Navigation and Key Handling

### Mode: `"file"`

Displays directories (sorted first) and filtered files. Filter `None` shows all files.

| Key | Action |
|-----|--------|
| `UP` / `DOWN` | Move cursor; auto-scroll |
| `OK` on directory | Enter directory (`_cwd = entry.path`, reload entries, reset focus/scroll) |
| `OK` on file | Call `on_select(path)` — does not pop; caller decides |
| `BACK` in subdirectory | Go up one level (`_cwd = _cwd.parent`) |
| `BACK` at root | `ctx.nav.pop()` |

### Mode: `"dir"`

Lists only subdirectories. Files are not shown. The user navigates into directories to find the target, then confirms the current directory.

| Key | Action |
|-----|--------|
| `UP` / `DOWN` | Move cursor; auto-scroll |
| `OK` on directory | Enter directory |
| `KEY1` | Call `on_select(_cwd)` — selects the current directory |
| `BACK` in subdirectory | Go up one level |
| `BACK` at root | `ctx.nav.pop()` |

### Entry loading (`_load_entries`)

Called on every `_cwd` change. Reads the directory, builds `_Entry` list:
- Mode `"file"`: dirs first (alphabetical), then files matching filter (alphabetical)
- Mode `"dir"`: dirs only (alphabetical)
- `PermissionError` / `OSError`: sets `_error`, entries become empty list

## Render

### Header

`draw_tool_header(draw, img, title)` + breadcrumb of `_cwd` relative to `_root`, truncated on the left if too wide (e.g. `…/utils/scripts`).

### Entry list

```
📁 scripts/        ← is_dir=True, icon fa-folder (0xF07B), suffix "/"
📁 utils/
📄 bar.js          ← is_dir=False, icon fa-file (0xF15B)
📄 foo.js
```

- Focused row: `BG_SECONDARY` background, `CYAN_500` text
- Unfocused dirs: `TEXT_SECONDARY`
- Unfocused files: `TEXT_PRIMARY`
- Scrollbar: `draw_scrollbar` from `flint/ui/widgets/scrollbar.py`

### Empty states

- Empty directory: centered `"Empty directory"` in `TEXT_MUTED`
- Read error: `draw_alert(img, ..., variant="error")` with `_error` message

### Footer (mode `"file"`)

```python
render_key_hints(draw, img, hints=[("▲▼", "Scroll"), ("OK", "Open"), ("BACK", "Back")])
```

### Footer (mode `"dir"`)

```python
render_key_hints(draw, img, hints=[("▲▼", "Scroll"), ("OK", "Open"), ("KEY1", "Select here"), ("BACK", "Back")])
```

## JsRunnerTool Integration

`FileBrowserScreen` replaces the entire list view of `JsRunnerTool`.

**Removed from js_runner:**
- `_scripts`, `_cursor`, `_scroll`, `_view` (list state)
- `_collect_scripts()`, `_search_dirs()`
- `_render_list()`, `_render_empty_help()`
- `_on_key_list()`

**Added to js_runner:**

```python
def init(self, ctx: FlintContext) -> None:
    ctx.nav.push(FileBrowserScreen(
        root=Path("/"),
        on_select=self._on_script_selected,
        mode="file",
        filter=".js",
        title="JS RUNNER",
    ))
    # remaining output state init...

def _on_script_selected(self, path: Path) -> None:
    self._current_script = path.name
    source = path.read_text(encoding="utf-8")
    self._run_script_source(source)
```

## Input Layer Fix

**`flint/input/keyboard_input.py`:** add `F1`–`F5` → `KEY1`–`KEY5` to `_PYGAME_KEY_MAP`.

**`flint/input/evdev_input.py`:** add TODO comment indicating that `KEY1`–`KEY5` need to be mapped to physical TCA8418 keys on the Cardputer hardware.

## Files Changed

| File | Change |
|------|--------|
| `flint/ui/screens/file_browser_screen.py` | New |
| `flint/ui/screens/__init__.py` | Export `FileBrowserScreen` |
| `tools/js/js_runner.py` | Remove list view, push `FileBrowserScreen` in `init` |
| `flint/input/keyboard_input.py` | Map F1–F5 to KEY1–KEY5 |
| `flint/input/evdev_input.py` | TODO comment for hardware key mapping |

## Out of Scope

- Bookmarks or favorites
- Search / filtering by name
- File metadata display (size, date)
- Multiple selection
