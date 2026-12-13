# ADR-0039

Title: APPLaunch-launched Flint uses the shared framebuffer display
Status: Accepted
Category: Architecture
Tags: [display, applaunch, framebuffer, wayland, cardputer]
Keywords: APPLaunch, WaylandSDLDisplay, FramebufferDisplay, FLINT_DISPLAY_BACKEND
Summary: The packaged `/usr/bin/flint` wrapper defaults Flint to the
CardputerZero framebuffer backend because APPLaunch leaves its loading screen
on that framebuffer while an external child runs. Direct Python launches keep
automatic backend selection and can use Wayland.
Related: ADR-0013 (logical image proxy), ADR-0020 (display geometry), ADR-0037
(deploy parity)
Date: 2026-12-13

---

## Context

The CardputerZero user session exposes `WAYLAND_DISPLAY=wayland-0`. Flint's
display factory therefore selected `WaylandSDLDisplay` when started from the
installed `/usr/bin/flint` wrapper. APPLaunch itself uses the CardputerZero
framebuffer and displayed its loading screen while the child Flint process
remained alive. During diagnosis, the APPLaunch child held Wayland/DRM
resources; a direct test with Wayland disabled rendered Flint's startup screen
to the 320×170 panel framebuffer.

APPLaunch's `Terminal=false` contract launches the executable directly and
waits for the child to exit. The launcher-visible display surface for the
external app must therefore be the framebuffer it leaves available.

## Decision

`flint.display.factory.build_display()` reads `FLINT_DISPLAY_BACKEND`:

- `framebuffer` selects `FramebufferDisplay`.
- `wayland` selects `WaylandSDLDisplay`.
- `auto` (the default) preserves existing target/session detection.

The installed `packaging/flint.wrapper` sets
`FLINT_DISPLAY_BACKEND=${FLINT_DISPLAY_BACKEND:-framebuffer}` so APPLaunch
launches write to the panel. A caller can explicitly override the setting.
Direct `python -m flint` and `make run-real` do not use that wrapper and retain
automatic Wayland selection when the session provides it.

`FramebufferDisplay` continues to discover the panel from the system rather
than hardcoding `/dev/fb0`; on the diagnosed `cpz`, that display is the
320×170 ST7789V panel.

## Consequences

- Launching Flint from APPLaunch replaces the loading view with Flint's own
  framebuffer UI instead of creating a Wayland surface behind the launcher.
- Direct launches under a Wayland desktop keep the existing SDL/Wayland path
  unless the user explicitly sets `FLINT_DISPLAY_BACKEND`.
- The `.deb` and `make deploy` both install the same wrapper, keeping the
  backend behavior consistent.

## Alternatives considered

1. **Always prefer Wayland when `WAYLAND_DISPLAY` exists.** Rejected for the
   installed APPLaunch path because it left the launcher's framebuffer loading
   view visible while Flint rendered to a separate Wayland surface.
2. **Remove Wayland support.** Rejected because direct development and
   Wayland-session runs already use `WaylandSDLDisplay` successfully.
3. **Unset `WAYLAND_DISPLAY` globally.** Rejected because it would change
   direct Wayland runs rather than only the APPLaunch entry point.
