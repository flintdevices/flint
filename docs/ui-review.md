# UI Review Checklist

Items to verify on every UI implementation. Discovered during visual testing in the emulator.

---

## Footer / Key Hints

### Standard: always use `render_key_hints`

All screens and tools **must** use `render_key_hints(draw, img, hints)` for the footer bar.
Never write bracket-style hint strings (`[OK] Run`, `[BACK]`) directly via `draw.text`.

**Violation found:** [pixie/screens/rich_output_screen.py](../pixie/screens/rich_output_screen.py) — `_render_footer` writes `"[◄ ►] SCREENS"` and `"[BACK]"` as plain text instead of using `render_key_hints`.

**Required fix:** Replace the custom footer in `RichOutputScreen._render_footer` with:
```python
from pixie.key_hints import render_key_hints
render_key_hints(draw, img, [("◄ ►", "Screens"), ("BACK", "Back")])
```

---

## Scale-Aware Drawing (render_scale > 1)

### Do not call `ImageDraw.Draw(img)` inside screens, widgets, or primitives that take `draw`

When `render_scale > 1` (emulator), `img` is a `LogicalImage` proxy. Calling `ImageDraw.Draw(img)` on it bypasses `ScaledDraw` and draws at 1× on the physical canvas. Coordinates appear at half the expected position.

**Pattern to avoid:**
```python
# WRONG — bypasses ScaledDraw, breaks in emulator
from PIL import ImageDraw
ImageDraw.Draw(img).rectangle([(x0, y0), (x1, y1)], fill=color)
```

**Correct pattern:**
```python
# RIGHT — goes through ScaledDraw, scales to physical automatically
draw.rectangle([(x0, y0), (x1, y1)], fill=color)
```

For shadows, use `draw_shadow(draw, xy, level=1|2)` from `pixie.primitives` instead of `_draw_shadow(img, ...)`.

For alpha blending (`draw_alert` and similar), pass `draw=draw` so text after the blend is also scaled.

**Known violations fixed:**
- `pixie/screens/list_menu_screen.py` — selected row highlight used `ImageDraw.Draw(img)` directly (fixed: now uses `draw.*` and `draw_shadow`)
- `pixie/key_hints.py` — `render_key_hints` used `pil_draw.rectangle/line` for button backgrounds (fixed: now uses `draw.*`)
- `pixie/primitives.py` — `_blend_rgba_over_rgb` crashed on size mismatch with `LogicalImage` (fixed: resize to overlay size)
- `pixie/primitives.py draw_tool_header` — solid fill and gradient used `pil_draw = ImageDraw.Draw(img)`, filling only the left half of the physical canvas; gradient loop used per-row `img.crop/paste` at logical coordinates (fixed: solid fill and top-edge line via `draw.*`; gradient replaced with a single RGBA overlay paste)
- `pixie/primitives.py draw_badge` — RGBA background blend (`_blend_rgba_over_rgb` + `img.paste(blended_rgb)`) replaced the entire physical canvas with a downscaled+upscaled version, blurring all prior ScaledDraw content; the alpha=20/255 fill (~8% opacity) is imperceptible (fixed: when `draw` is provided, skip RGBA fill entirely and render border+shadow+text through `draw.*`)

---

## RGBA Overlay: Safe vs Unsafe `img.paste`

`LogicalImage.paste(im, box, mask)` scales `im` (and `mask`) from logical to physical before compositing. Two distinct patterns:

### Safe — partial overlay with alpha mask
```python
overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))  # img.size = logical (320, 170)
ImageDraw.Draw(overlay).rectangle([x0, y0, x1, y1], fill=(r, g, b, alpha))
img.paste(overlay, (0, 0), overlay)  # mask = overlay alpha channel
```
- Areas outside the rect are transparent → existing canvas pixels are unchanged.
- LogicalImage scales the 320×170 overlay to 640×340, composites only where alpha > 0.

### Unsafe — full-canvas RGB paste without mask
```python
blended_rgb = _blend_rgba_over_rgb(img, overlay)  # returns 320×170 RGB
img.paste(blended_rgb)  # no mask — replaces ENTIRE physical canvas
```
- LogicalImage scales the 320×170 RGB to 640×340 and pastes it with no mask.
- All ScaledDraw-rendered content (crisp 2× text, border lines) is downsampled and re-upsampled → blurred.
- **Never use `img.paste(rgb_image)` without a mask when `img` may be a LogicalImage.**
