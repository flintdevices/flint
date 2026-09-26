# ADR-0020

Title: Raise the typography size floor to 12px and decouple row/header/footer heights from font size
Status: Proposed
Category: Architecture
Tags: [pixie, typography, fonts, readability, layout, design-system]
Keywords: TEXT_SIZE, font_size_xs, font_size_sm, ROW_H, HEADER_H, FOOTER_H, HINT_H, JetBrains Mono, M5Stack font guidance, row height coupling
Summary: M5Stack's own AppStore guidance sets 12px as the minimum readable size; flint's `TEXT_SIZE["xs"]`/`["sm"]` (9px/10px) sit below that floor and are the dominant body-text size across ~70 files. This ADR raises the floor to 12px and derives row/header/footer heights from font metrics instead of duplicating hand-tuned literals per screen and per tool.
Related: ADR-0010, ADR-0013, ADR-0017
Date: 2026-09-25

---

## Context

M5Stack's official CardputerZero app development guidelines recommend, for installed system fonts (DejaVu Sans/Serif for Latin scripts, JetBrains Mono for terminals/code, Noto CJK for CJK): **12px or larger, Regular weight or heavier, for good display quality**.

flint's typography scale (`pixie/tokens.py`):

```python
TEXT_SIZE = {"xs": 9, "sm": 10, "base": 12, "md": 14, "lg": 16, "xl": 20,
             "2xl": 24, "3xl": 32, "4xl": 40, "5xl": 56, "6xl": 64, "7xl": 80}
```

`xs` (9px) and `sm` (10px) sit below the recommended floor, and they are not edge cases — they are the *dominant* body-text size in the codebase:

- `font_size_xs` / `TEXT_SIZE["xs"]`: 94 call sites
- `font_size_sm` / `TEXT_SIZE["sm"]`: ~104 call sites (81 via `Theme.font_size_sm` + 23 direct)
- Together they appear across **70 files**: nearly every widget/screen in `pixie/` (`ScrollableTable`, `FormScreenBase`, `ListMenuScreen`, `StatCard`, `Modal`, key hints, status bar, …) plus ~35 tool screens (`tools/wifi/*`, `tools/net/*`, games, etc.).

The font *family* is not the problem: `flint/display/theme.py` and `pixie/font.py` already load `JetBrainsMono-Regular.ttf` / `-Bold.ttf` from `flint/assets/fonts/`, with DejaVu Sans as a system fallback — which is exactly what M5Stack recommends for terminal/code UI. `docs/design-system.md` documents JetBrains Mono as the UI/code font already. No asset or licensing work is needed for the font family itself.

ADR-0010 ("UI visual identity refresh") had originally proposed adopting pixel-art bitmap fonts (Born2bSportyV2 for display, haxrcorp4089 for body) with a bold variant for selection state. That ADR is still `Proposed` and was never carried through on the font choice — the codebase converged on a scaled JetBrains Mono TTF instead, which already satisfies bold-as-selection via `load_bold_font()`. This ADR treats the JetBrains Mono TTF stack as the settled font family and scopes itself to fixing its **size floor**, not to re-opening the bitmap-font proposal.

Separately, row/header/footer heights are **not derived from font size** — they are independent literal constants duplicated per file:

```
pixie/primitives.py:            HEADER_H = 18
pixie/key_hints.py:              HINT_H  = 13
pixie/screens/form_screen_base.py: _ROW_H = 14
pixie/widgets/scrollable_table.py: _ROW_H = 14
tools/wifi/*.py, tools/net/*.py, …: _HEADER_H = 18, _ROW_H = 14, _FOOTER_H = 14  (repeated ad hoc in ~20 tool files)
```

These values were hand-tuned against glyphs rendered at 9-10px. Raising `xs`/`sm` without touching them risks vertical clipping, text colliding with row icons/badges, and incorrect "visible rows" counts in scrollable tables — none of which is caught by `make test` (layout/glyph overflow is not covered by existing tests; it requires visual inspection in the emulator).

## Decision

1. **Raise the readable-text floor to 12px.** `TEXT_SIZE["base"]` (12px) becomes the minimum size used for anything a user reads as text — labels, menu items, table cells, form rows, key hints. `xs` (9px) is reserved for non-paragraph glyphs only (e.g. a single status dot/badge character), never for words a user needs to read.
2. **`sm` is redefined to be ≥ 12px** (or retired in favor of `base` at call sites that used it for body/menu text — to be decided per call site during migration, not blanket-renamed).
3. **Row/header/footer height constants are derived from font metrics**, not hand-picked literals. A shared helper in `pixie` (e.g. `pixie.layout.row_height(font_size, pad)`) computes `HEADER_H`, `HINT_H`, and every per-tool `_ROW_H`/`_HEADER_H`/`_FOOTER_H` from the active `TEXT_SIZE` entry plus fixed padding, so a future scale change does not require re-deriving ~30 magic numbers by hand.
4. **Migration executed in two phases**, each independently validated in the emulator (no automated test covers glyph/row overflow today):
   - **Phase 1 — pixie core**: widgets and screens in `pixie/` (the reused layer). Fixing this phase resolves the majority of tool screens for free, since most tools compose pixie widgets rather than drawing rows themselves.
   - **Phase 2 — tools with local literals**: the ~20-35 tool files that redeclare `_ROW_H`/`_HEADER_H`/`_FOOTER_H` instead of importing pixie's derived constants. Migrate these to import from the shared helper instead of keeping local copies.

## Consequences

- Every screen with a fixed `_ROW_H` tuned to 9-10px glyphs must be re-validated for clipping/overflow before merge — this is manual, screen-by-screen, in the emulator.
- Scan/list tables (wifi, net scanners) will show fewer visible rows per screen at the larger font; pagination and "N of M" scroll math in those tools needs re-checking, not just re-rendering.
- Does not address per-board display geometry (ADR-0017, still `Proposed`). A smaller physical panel (e.g. a 250×122 e-ink board) may not have room for a 12px floor at the same information density — flagged as a follow-up for whoever implements ADR-0017, not solved here.
- No change to font family or asset files — JetBrains Mono/DejaVu Sans already satisfy M5Stack's recommended terminal font family; this ADR is scoped to size and layout coupling only.
- Once merged, `docs/design-system.md`'s typography scale table must be updated to match (`text-xs` currently documented as 10px vs. the actual `TEXT_SIZE["xs"] = 9` — a pre-existing drift this migration should also close).

## Alternatives Considered

1. **Ad hoc per-screen bump, leave `xs`/`sm` definitions untouched.** Rejected — reintroduces an inconsistent scale and defeats `pixie/tokens.py` as the single source of truth for typography, which the pixie extraction-readiness checklist depends on.
2. **Adopt the pixel-art bitmap fonts originally proposed in ADR-0010 (Born2bSportyV2/haxrcorp4089) instead of scaling the existing TTF.** Rejected for now — no evidence bitmap fonts solve legibility better than a plain size increase, it's a strictly larger migration (new asset pipeline, glyph coverage, licensing check), and it diverges further from M5Stack's own recommended font stack (DejaVu Sans / JetBrains Mono / Noto CJK), which the current TTF setup already matches.
3. **Increase physical display resolution/DPI at the hardware layer.** Out of scope — this is a software-only fix; hardware is fixed per board profile (ADR-0017).
