# Pixie Full Adoption — Design Spec

**Date:** 2026-06-19
**Scope:** Migrate all tools to use every available pixie component where applicable. Zero custom drawing outside widgets, primitives, and `Canvas`.

---

## Problem

Six pixie components exist but are not used in tools:

| Component | Status |
|---|---|
| `DetailScreen` | Zero usage in tools |
| `ListMenuScreen` | Only used in shell (main menu), never in tools |
| `Canvas` widget | Only in infra (reel compositor / lint guard) |
| `CarouselScreen` | Only in screenshot capture script and shell |
| `draw_scrollbar` | Only in `cctv_scanner.py` |
| `draw_tool_header` primitive | Sporadically skipped in favour of manual header drawing |

Several tools also violate the **draw-free rule** from `pixie/CLAUDE.md`: direct `draw.text`, `draw.rectangle`, `draw.line` calls in `render()` outside of widget/primitive wrappers.

---

## Goals

1. All pixie screens/widgets/primitives are used where they apply.
2. No tool calls PIL draw methods directly outside of a `Canvas` painter.
3. No tool reimplements list navigation, tab switching, or key-value rendering that pixie already provides.
4. Tool logic (threading, HAL, state machines) is untouched.

---

## Non-goals

- Adding new pixie components.
- Changing tool UX or flows (same navigation, same information shown).
- Modifying game logic in snake/tetris/pong.
- Changing `eapol_inject.py` beyond replacing the manual header with `draw_tool_header`.

---

## Per-tool changes

### 1. `tools/system/about.py` — `DetailScreen` × 2 + `Canvas` for logo

**Current:** Two manual tabs (INFO, CONTRIB) with `_tab` index, custom header with underline indicator, direct `c.text()` for all rows, direct `img.paste()` for logo.

**After:**
- Remove `_tab`, `_render_info`, `_render_contributors`, the manual tab header block.
- Create two `DetailScreen` instances at `__init__` time: `self._info_screen` and `self._contrib_screen`.
  - `_info_screen` fields: `[DetailField("version", "Version", _VERSION), DetailField("platform", "Platform", _PLATFORM), DetailField("repo", "Repo", _REPO_URL), DetailField("license", "License", _LICENSE), DetailField("desc", "Desc", _DESCRIPTION)]`
  - `_contrib_screen` fields: `[DetailField(f"c{i}", name, name) for i, name in enumerate(_CONTRIBUTORS)]`
- `self._tab = 0` (0 = info, 1 = contrib) remains for LEFT/RIGHT switching.
- `render()` delegates to `self._info_screen.render(c, img, theme)` or `self._contrib_screen.render(c, img, theme)` based on `_tab`.
- Logo (`img.paste`) is kept as a `Canvas` painter injected above the `DetailScreen` field list on the INFO tab — rendered before calling `_info_screen.render()` into a sub-rect, or simply kept as `img.paste` which is not a draw call (it is an Image method, not `ImageDraw`, so it does not violate the draw-free rule). **Decision: `img.paste` is not a RenderTarget call — it is allowed as-is.**
- `on_key` LEFT/RIGHT changes `_tab`; BACK returns `"BACK"`. Delegates UP/DOWN to the active screen's `on_key`.
- Key hints come from `DetailScreen` automatically.

### 2. `tools/net/dns_spoof.py` — `DetailScreen` for STATUS view

**Current:** `_render_status` draws Status/Iface/Site/ERR with direct `c.text()` calls at hardcoded `y` offsets.

**After:**
- Add `self._status_screen: DetailScreen | None = None`.
- In `_render_status()`, build `DetailScreen` fields from current state and call `_status_screen.render()`.
- Fields: `[DetailField("status", "Status", status_text, accent=running), DetailField("iface", "Iface", self._iface), DetailField("site", "Site", self._site), DetailField("error", "Error", self._error or "—")]`
- `_on_key_status` passes UP/DOWN to `_status_screen.on_key()` if the screen is set; OK/BACK stop the attack and nav_pop.
- `_render_header` in the STATUS view is replaced by the header built into `DetailScreen` (which uses `draw_tool_header` internally). Title: `"DNS SPOOF ●"`.
- The `_render_header` helper is deleted from the STATUS path; CONFIG path continues to use `ParamScreen` which has its own header.

### 3. `tools/wifi/multissid_tracker.py` — `ListMenuScreen` for devices view

**Current:** `_render_devices` renders `ScrollableTable` for the device list. `_selected_idx` is managed manually alongside `self._table.on_key()`. Two scroll counters exist: one in `_table` and one in the tool (`_selected_idx`).

**After:**
- Replace `self._table: ScrollableTable` with `self._list_screen: ListMenuScreen`.
- In `_on_probe`, after updating `_probes`, rebuild `_list_screen` items:
  ```python
  self._list_screen = ListMenuScreen(
      items=[
          ListItem(
              label=mac[-11:],
              sublabel=", ".join(sorted(ssids))[:32] or "<hidden>",
              badge="!" if mac in self._confirmed else None,
          )
          for mac, ssids in sorted(self._probes.items(), key=lambda kv: len(kv[1]), reverse=True)
      ],
      on_select=self._on_device_select,
  )
  ```
- `_on_device_select(idx)` sets `self._selected_idx = idx` and calls `self._nav_push("detail")`.
- `on_key` in `"devices"` view delegates UP/DOWN/OK to `self._list_screen.on_key()`.
- `_render_devices` calls `self._list_screen.render(c, img, theme)` — replacing all `self._table.render()` and manual empty-state text.
- Empty state (no rows) is still rendered manually before `ListMenuScreen` construction check, since `ListMenuScreen` with 0 items renders nothing.
- `_selected_idx` is still needed for the detail view look-up; it is set by `_on_device_select`.
- `_detail_scroll` and the detail rendering are untouched.
- `ScrollableTable` import is removed.

### 4. `tools/system/sysmon.py` — `Canvas` for custom views + `draw_tool_header`

**Current:** 4 views in one tool class with `_view_idx`, manual tab header with underline bar, `_render_dashboard`, `_render_cpu_graph`, `_render_network`, `_render_net_info` all calling `c.text`/`c.rectangle`/`c.line` directly.

**Dashboard view:** Key-value rows (CPU bar, TEMP, RAM, DISK, UP, LOAD). A `DetailScreen` would not work here because the CPU progress bar is custom. Wrap with `Canvas`.

**CPU Graph view:** Already uses `Sparkline` (correct). The Y-axis labels (`c.text` for 0/50/100%) are outside any widget — move them inside a `Canvas` painter that renders both the `Sparkline` and the axis labels.

**Network / Net Info views:** Iface + RX/TX rows with scroll. Use `ListMenuScreen`:
- Network: `ListItem(label=iface, sublabel=f"RX {fmt(rx)}  TX {fmt(tx)}")` per interface.
- Net Info: `ListItem(label=iface, sublabel=ip)` per interface.
- Both are read-only lists (no `on_select` action needed beyond visual scroll), so `on_select` is a no-op lambda.

**Tab header:** Replace the manual tab header block with `draw_tool_header` for the title, and render the tab underline indicator using `draw_badge` from `pixie.primitives` on the active tab label. If `draw_badge` doesn't fit semantically, use a `Canvas` to paint the tab strip only.

**Structure preserved:** `_view_idx` remains. LEFT/RIGHT still cycles views. No screen push/pop — views are still inline. This avoids a large structural refactor of a complex tool while still adopting pixie primitives.

### 5. `tools/games/snake.py`, `tetris.py`, `pong.py` — `Canvas`

**Current:** `render()` calls `c.rectangle()` directly for all grid cells, pieces, ball, paddles.

**After:** Extract the pixel-drawing block of each `render()` into a `_paint(draw, img, rect)` method and wrap it in `Canvas(painter=self._paint)`. The `Canvas.render(c, img, rect)` call replaces all direct draw calls in `render()`. Game state, logic threads, input handling — untouched.

Pattern per game:
```python
def render(self, c, img, theme=None) -> None:
    draw_tool_header(...)
    canvas = Canvas(painter=self._paint_board)
    canvas.render(c, img, board_rect)
    # sidebar stats (score etc.) also go through Canvas or StatCard
    render_key_hints(...)

def _paint_board(self, draw, img, rect) -> None:
    # all former c.rectangle() / c.text() calls, now in local coords
```

For **snake**: board rect = `(_BOARD_X, _BOARD_Y, _BOARD_PX_W, _BOARD_PX_H)`. Sidebar (SCORE + hints) moves to a second `Canvas` or individual `StatCard`.

For **tetris**: board + next-piece preview + sidebar stats each get their own `Canvas` or `StatCard`/`StatsGrid`.

For **pong**: single `Canvas` covering the play area.

### 6. `tools/rf/rf_scan.py` — `Canvas` for signal bars

**Current:** Signal strength visualization draws rectangles directly.

**After:** Wrap the bar-drawing block in `Canvas(painter=self._paint_signal)`.

### 7. `tools/wifi/eapol_inject.py` — `draw_tool_header` primitive

**Current:** Manual header: `c.rectangle(...)` + `c.text("EAPOL INJECT")` + `c.text(mode_badge)` + `c.line(...)`.

**After:** Replace with `draw_tool_header(c, img, "EAPOL INJECT", ...)`. The mode badge (ACTIVE/PASSIVE) can be rendered via `draw_badge` primitive to the right of the header, or kept as a short `Canvas` painter on the header area. This is a minimal change — one helper call replacing ~4 draw calls.

---

## What is not touched

| Tool | Reason |
|---|---|
| `karma.py` | Already has `NavigationMixin` + `ParamScreen` + `ScrollableTable`. Custom header is minimal. Attack/PROBES/ATTACK flow is complex and working. |
| All shell tools | They use `CommandRunnerScreen` / `OutputScreen` correctly. |
| `wifi_scan.py`, `station_scan.py`, `probe_scan.py` | Already use `RichOutputScreen` / `ScrollableTable`. |
| `gps_info.py` | Already uses `StatsGrid`/`StatCard` for the main view. HDOP/SPEED second row is minor. |

---

## Contracts and constraints

- `DetailScreen.render(draw, img, theme)` — `theme` is passed directly from the tool's `render()` argument. No re-wrapping.
- `ListMenuScreen.render(draw, img, theme)` — same. Theme must be a `ThemeProvider` (has `.bg`, `.fg`, `.accent`, `.muted`, `.font_size_sm`, `.status_bar_h`, `.padding_x`, `.padding_y`).
- `Canvas` painter receives a `ClippedDraw` — coordinates are local (0,0 = top-left of the rect). The painter must not call `img.paste` (that operates in absolute coords). Logo paste in `about.py` stays outside Canvas.
- `draw_tool_header` is from `flint.ui.primitives` (re-exported from `pixie.primitives`). It fills the header row including the line separator.
- All tools continue to import from `flint.ui.*` or `pixie.*` — no new dependencies.
- `make lint` and `make test` must pass after each tool migration.

---

## Testing approach

Each tool migration is verified with `FLINT_MOCK_HAL=1 pytest tests/test_<tool_id>*.py -v` after the change. Where no existing test covers render, a basic render smoke test is added (instantiate tool, call `render()` with a mock image, assert no exception). Games are verified by running `make test` — they have existing tests.

---

## Implementation order

1. `eapol_inject.py` — smallest change, validates `draw_tool_header` pattern
2. `dns_spoof.py` — `DetailScreen` for STATUS, bounded scope
3. `about.py` — `DetailScreen` × 2, validates tab switching with delegated screens
4. `multissid_tracker.py` — `ListMenuScreen`, validates `on_select` + `_nav_push` pattern
5. `sysmon.py` — most complex: `Canvas` + `ListMenuScreen` for Network/NetInfo, tab header cleanup
6. `snake.py` / `tetris.py` / `pong.py` — `Canvas` painter extraction
7. `rf_scan.py` — `Canvas` for signal bars
