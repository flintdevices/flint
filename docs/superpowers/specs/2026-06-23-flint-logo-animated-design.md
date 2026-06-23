# Flint Logo Animated — Design Spec

**Date:** 2026-06-23
**Status:** Approved

## Summary

Create a procedural, frame-animated version of the Flint logo (arrowhead with cyan cat-eye) to replace the static `flint_mascot_pixeled.png` in the bootstrap splash screen. The logo is drawn entirely in Python/PIL — no PNG dependency — following the same pattern as `flint/gotchi/pet.py`.

## Scope

- New file: `flint/gotchi/logo.py`
- Modified file: `flint/ui/screens/bootstrap_screen.py`
- No changes to `pixie/`

## New file: `flint/gotchi/logo.py`

Single public function:

```python
def draw_flint_logo(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int) -> None:
    ...
```

### Drawing layers (bottom to top)

1. **Arrowhead body** — dark polygon with 8 points forming the flint-stone silhouette. Base fill `#1a1e30`, outline `#2a3060`.
2. **Facets** — 4 convex polygon regions over the body surface, slightly lighter/darker shades (`#22283e`, `#1e243a`, `#242a40`, `#1c2238`). Give the stone a geometric, multi-faceted look.
3. **Crack** — 4-segment polyline running from near the tip toward the eye. Stroke in `CYAN_500` (`#06b6d4`), width 1–2 px. Small glow dot at the upper junction.
4. **Eye outer glow** — large translucent ellipse in cyan, alpha ~12%, behind the eye proper.
5. **Eye sclera** — dark ellipse (`#0a2040`).
6. **Iris** — medium ellipse (`#0e4d7a`).
7. **Pupil/iris core** — cyan ellipse (`#00bcd4`), slightly taller than wide (cat-eye vertical slit feel).
8. **Pupil slit** — narrow dark vertical ellipse (`#001a2e`) over the core.
9. **Highlight** — small white ellipse (alpha ~60%) offset upper-right of iris.
10. **Eyelid (blink)** — clipped rectangle over the eye that covers the top portion as `lid_t` goes from 0→1. Drawn only when `lid_t > 0`.
11. **Eye outline** — stroke on the eye ellipse, dark blue, width 0.8 px.

### Blink animation

```
FPS        = 20                   # logo renders at 20 fps in the splash screen
PERIOD     = FPS * 3              # blink every 3 seconds (60 frames)
CLOSE_F    = 4                    # frames to fully close lid
OPEN_F     = 14                   # frames to fully open lid

phase = frame % PERIOD
if phase < CLOSE_F:
    lid_t = phase / CLOSE_F        # 0 → 1  (fast close)
elif phase < CLOSE_F + OPEN_F:
    lid_t = 1 - (phase - CLOSE_F) / OPEN_F  # 1 → 0  (slow open)
else:
    lid_t = 0                      # fully open
```

`lid_t = 0` → no lid drawn. `lid_t = 1` → lid fully covers eye.

### Dimensions

Logo fits in ~68 × 84 logical pixels, centered on `(cx, cy)`. No `tier` or `state` parameter needed (used only in splash, always the same look).

## Modified file: `flint/ui/screens/bootstrap_screen.py`

Override `_render_splash()` in the existing `BootstrapScreen` subclass:

```python
def _render_splash(self, draw, img, w, h):
    from flint.gotchi.logo import draw_flint_logo

    font_xl = load_font(TEXT_SIZE["xl"])
    font_xs = load_font(TEXT_SIZE["xs"])

    LOGO_H = 84
    title_h = 26
    version_h = 14
    gap = 6
    total_h = title_h + gap + LOGO_H + gap + version_h
    y = (h - total_h) // 2

    # Title
    title = "FLINT"
    tw = int(draw.textlength(title, font=font_xl))
    draw.text(((w - tw) // 2, y), title, font=font_xl, fill=CYAN_500)
    y += title_h + gap

    # Animated logo
    frame = int(self._elapsed * 20)   # 20 fps
    draw_flint_logo(draw, w // 2, y + LOGO_H // 2, frame)
    y += LOGO_H + gap

    # Version
    if self._version:
        ver_text = f"v{self._version}"
        vw = int(draw.textlength(ver_text, font=font_xs))
        draw.text(((w - vw) // 2, y), ver_text, font=font_xs, fill=TEXT_MUTED)
```

`self._elapsed` is already updated by `tick(dt)` in the parent class — no additional state needed.

The `mascot` parameter passed to `super().__init__()` becomes `None` (the animated logo replaces it).

## What does NOT change

- `pixie/screens/bootstrap_screen.py` — untouched
- `flint/gotchi/pet.py` — untouched
- The `mascot` parameter interface in pixie — still exists, flint just stops passing a value

## Testing

- `make test` — no new tests needed (drawing functions are pure PIL, no logic branches to unit-test)
- Visual verification via `make run` emulator: confirm logo renders, eye blinks at ~3 s intervals
- Per MEMORY: do not use `make run` to debug; use `python3` snippet or pytest if something breaks

## File layout after implementation

```
flint/gotchi/
  pet.py          (unchanged)
  logo.py         (new)

flint/ui/screens/
  bootstrap_screen.py   (override _render_splash, remove mascot PNG load)
```
