# ADR-0013

Title: LogicalImage proxy — img in render() always carries logical dimensions, never physical
Status: Accepted
Category: Architecture
Tags: [pixie, rendering, hidpi, emulator, coordinates]
Keywords: img.width, img.height, LogicalImage, render_scale, HiDPI, ScaledDraw, physical, logical
Summary: When render_scale > 1 (emulator HiDPI), AppShell wraps the physical PIL canvas in a LogicalImage proxy that reports logical dimensions (320×170). Screens must use img.width/img.height for layout — never PIL pixel-level operations — and must not assume img is a plain PIL.Image.
Related: ADR-0003, ADR-0009
Date: 2026-06-20

---

## Context

The emulator (pygame) window is larger than the hardware display (EMULATOR_SCALE=2 → 640×340 window for a 320×170 logical canvas). Before this decision, the pipeline always rendered into a 320×170 PIL image and pixel-doubled it with `Image.Resampling.NEAREST` before sending it to pygame. This gave zero quality benefit from the larger window — fonts were still 12 px, just blocky.

The fix — rendering into a 640×340 physical canvas and letting `ScaledDraw` scale all coordinates and fonts 2× — exposed a structural problem: every pixie screen queries `img.width`/`img.height` to compute layout (right edges, bottom margins, content height, overlay sizes). When `img` was the physical 640×340 canvas, these queries returned physical values that passed through `ScaledDraw` and got doubled again, breaking every screen layout.

## Decision

1. **`AppShell.render()` separates physical canvas from the image passed to screens.**
   - Creates `physical = Image.new("RGB", (logical_w * scale, logical_h * scale))`.
   - Passes `physical` to `draw_factory` → `ScaledDraw(physical, scale=scale)`.
   - When `scale > 1`, wraps `physical` in `LogicalImage(physical, scale)` and passes the proxy as `img` to `screen.render(draw, img, theme)`.

2. **`LogicalImage` is a thin proxy** that:
   - Reports `width = physical.width // scale`, `height = physical.height // scale`, `size = (width, height)`, `mode`.
   - Scales overlays and their paste boxes before compositing onto the physical canvas.
   - Delegates all other attribute access to the physical image via `__getattr__`.

3. **Contract enforced on screen authors:**
   - `img.width` and `img.height` ALWAYS equal `caps.display_width` and `caps.display_height` (logical space). This invariant is maintained by AppShell regardless of render_scale.
   - Screens MUST use `img.width`/`img.height` for layout geometry only.
   - Screens MUST NOT call raw PIL operations on `img` that depend on physical pixel count: `img.tobytes()`, `img.getdata()`, `img.getpixel()`, `img.putpixel()`, `img.save()`, or direct array access.
   - **Safe overlay pattern:** `overlay = Image.new("RGBA", img.size, (0,0,0,0))` + draw on `overlay` + `img.paste(overlay, (0, 0), overlay)`. `LogicalImage.paste()` scales the RGBA overlay to physical size before compositing; pixels outside the drawn area are transparent, so the physical canvas is unchanged in those regions.
   - **Unsafe pattern (footgun):** `blended = _blend_rgba_over_rgb(img, overlay); img.paste(blended)`. The `blended` result is a full-canvas RGB image at logical resolution. `LogicalImage.paste()` scales it to physical and replaces the ENTIRE canvas, downsampling and re-upsampling all prior ScaledDraw content (fonts, borders) → visible blur. Never paste a full-canvas RGB without a mask.

4. **`ScaledDraw` coordinates are always logical.** Every `draw.text/rectangle/line/ellipse` call receives coordinates in the logical 320×170 space. `ScaledDraw` multiplies by `scale` before writing to the physical canvas. Font objects loaded via `pixie.font` are at logical sizes; `ScaledDraw._scale_font()` reloads them at `size × scale` using the FreeType path/size attributes (cached per call).

5. **Hardware target (scale=1) is unchanged.** `LogicalImage` is not instantiated; `img` is the bare `PIL.Image` as before. No performance overhead.

## Consequences

- **All existing screens work without modification.** Their `img.width`/`img.height` calls return logical dimensions via the proxy; their overlay patterns work because `LogicalImage.paste()` scales automatically.
- **New screens are safe by default** as long as they follow the established `img.width`/`img.height` + `img.paste()` pattern. The only footgun is raw PIL pixel access on `img`, which is already banned by ADR-0009's draw-free rule.
- **`LogicalImage` is not exported from pixie's public API.** It is an implementation detail of `AppShell`. Screens and widgets never import or instantiate it.
- The `type: ignore[arg-type]` suppressions in `AppShell.render()` where `LogicalImage` is passed as `Image.Image` are intentional — `LogicalImage` satisfies the duck-type contract but is not a subclass.

## Alternatives Considered

**A. Make all screens use `caps.display_width`/`caps.display_height` instead of `img`.**
Rejected. Requires changing 17+ `render(draw, img, theme)` methods and adding `caps` to every signature, including the `Screen` protocol. High churn; the proxy achieves the same result transparently.

**B. Keep rendering at 320×170 and upscale with LANCZOS.**
Rejected. LANCZOS on an already-rasterised 320×170 image is smoother than NEAREST but cannot recover sub-pixel detail — fonts are still rendered at 12 px, just blurred rather than blocky. Native 2× rendering with `ScaledDraw` produces genuinely sharper output.

**C. Use `NEAREST` upscale (previous behaviour).**
Rejected. Every pixel is duplicated 1:1; no quality improvement from the larger window; text is blocky at any emulator window size.
