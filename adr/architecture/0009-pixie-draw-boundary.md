# ADR-0009

Title: Tools and flint/ui/ must draw exclusively through the pixie layer
Status: Accepted
Category: Architecture
Tags: [ui, pixie, draw-guard, isolation, design-system]
Keywords: pixie, draw, ImageDraw, RenderTarget, draw-guard, isolation, tools, flint.ui
Summary: No tool or flint/ui/ module may call PIL.ImageDraw directly. All drawing goes through pixie primitives (widgets, screens, AppShell). import-linter enforces the pixie→no-flint boundary; a draw-guard enforces the no-direct-draw boundary in the opposite direction.
Related: ADR-0003
Date: 2026-06-19

---

## Context

Before pixie existed, tools called `ImageDraw.Draw(img)` directly and painted to the PIL image however they liked. Each tool reinvented header layout, color tokens, font sizes, and key-hint footers. The result was visual inconsistency and duplicated layout logic scattered across ~30 tools.

ADR-0003 introduced the Screen protocol and AppShell, which centralised navigation and status-bar rendering. However it did not prevent tools from bypassing the UI kit and drawing directly to the PIL image via `ImageDraw`. The `render(draw, img, theme)` signature handed tools a raw `ImageDraw` object, which kept the escape hatch open.

The `pixie/` package (introduced alongside this ADR) provides:
- Five injected-protocol interfaces (`RenderTarget`, `Capabilities`, `ThemeProvider`, `StatusProvider`, `ProcessRunner`) with accompanying mocks.
- Widget and screen primitives that compose those protocols.
- An `AppShell` and `CommandRunnerScreen` that implement full tool UIs without any `flint.*` imports.

The goal is to close the direct-draw escape hatch at both ends:
1. `pixie` must never import `flint` (already enforced by `import-linter`).
2. Tools and `flint/ui/` must never import `PIL.ImageDraw` or call `ImageDraw.Draw()` directly — all drawing must flow through pixie.

Without a hard boundary, the pixie layer becomes optional and the design system drifts back to per-tool custom drawing.

## Decision

1. **No direct PIL draw calls in tools or UI kit.** `tools/` and `flint/ui/` must not import `PIL.ImageDraw` or construct `ImageDraw` objects. All drawing is expressed through pixie widgets, screens, and primitives (`draw_tool_header`, `draw_button`, `draw_card`, etc.) or through `RenderTarget`-typed parameters.

   Exemptions: `flint/display/` (low-level framebuffer compositor) and `flint/gotchi/` (sprite animation engine) are infrastructure layers that legitimately own raw PIL surfaces. The draw-guard does not apply to them.

2. **draw-guard lint rule.** A grep-based CI check (added to `make lint`) rejects any file under `tools/` or `flint/ui/` that contains `ImageDraw` as an import or constructor call. Files under `pixie/`, `flint/display/`, and `flint/gotchi/` are exempt.

3. **`ClippedDraw` as the safe escape hatch.** When a widget or screen needs to paint at an absolute pixel position, it receives a `ClippedDraw` (a `RenderTarget` wrapper) from its parent canvas. Direct `ImageDraw` construction is never needed outside `pixie/render_target.py`.

4. **`render(draw, img, theme)` signature is deprecated for new screens.** New tool screens implement `render(rt: RenderTarget, theme: ThemeProvider)` via the pixie `Screen` protocol. The legacy signature is kept temporarily for existing tools during migration.

5. **import-linter already enforces the reverse boundary** (`pixie` → no `flint`). This ADR adds the complementary forward boundary (`tools/`, `flint/ui/` → no direct `ImageDraw`).

## Consequences

**Positive:**
- Visual consistency enforced at the lint level — no tool can accidentally diverge from the design system.
- Testability: tool render logic can be tested with `MockRenderTarget` without a pygame window or real PIL image.
- The pixie kit becomes the single source of truth for all layout decisions.

**Negative:**
- Pixie primitives must expose every layout need tools currently express via direct drawing; gaps require adding new primitives before a tool can be migrated.
- *(Migration complete as of 2026-06-19: `tools/` and `flint/ui/` contain zero `ImageDraw` references.)*

**Neutral:**
- The `ClippedDraw` escape hatch is intentionally narrow: it is a `RenderTarget`, not a raw `ImageDraw`, so it still flows through the pixie surface.

## Alternatives Considered

1. **Soft convention only (no lint enforcement).** Relying on code review to catch direct `ImageDraw` usage has already failed — the existing codebase has ~30 tools with direct draw calls. Lint enforcement is necessary.

2. **Wrap `ImageDraw` in a flint-side adapter instead of pixie.** This would keep the adapter in `flint/ui/` rather than `pixie/`. Rejected because it would require `pixie` to import from `flint`, violating the isolation boundary enforced by ADR-0003 and the `import-linter` contract.

3. **Subclass `ImageDraw.ImageDraw` and override it everywhere.** Monkey-patching PIL is fragile and invisible to static analysis. The Protocol + lint approach is explicit and tool-independent.
