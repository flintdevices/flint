import signal
import threading
import time

from flint.config import FLINT_TARGET, TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_FLIPPERONE, HEADLESS, DISPLAY_WIDTH, DISPLAY_HEIGHT, EMULATOR_SCALE
from flint.core.context import FlintContext
from flint.core.dependency import collect_deps
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.shell.shell import Shell
from flint.web.screen_cast import ScreenCast


def build_context(screen_cast=None, remote_input=None) -> FlintContext:
    hal = get_hal()
    return FlintContext(hal=hal, screen_cast=screen_cast, remote_input=remote_input)


def _build_display(caps=None):
    import os
    if HEADLESS:
        from flint.display.null_display import NullDisplay
        return NullDisplay()
    if caps is not None:
        from flint.hal.capabilities import PixelFormat
        if caps.pixel_format == PixelFormat.MONO1BIT:
            from flint.display.eink_display import EinkDisplay
            return EinkDisplay(caps)
    if FLINT_TARGET == TARGET_FLIPPERONE:
        raise NotImplementedError("Flipper One target is not yet implemented")
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay(caps)
    if os.environ.get("WAYLAND_DISPLAY"):
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        return WaylandSDLDisplay(caps)
    from flint.display.framebuffer import FramebufferDisplay
    return FramebufferDisplay(caps)


def _build_inputs(remote_input):
    inputs = [remote_input]
    if FLINT_TARGET == TARGET_EMULATOR and not HEADLESS:
        from flint.input.keyboard_input import KeyboardInput
        inputs.append(KeyboardInput())
    elif FLINT_TARGET != TARGET_EMULATOR:
        try:
            from flint.input.evdev_input import EvdevInput
            inputs.append(EvdevInput())
        except Exception:
            pass
    return inputs



def _run_bootstrap(display, inputs, registry, caps=None) -> bool:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.screens.bootstrap_screen import BootstrapScreen, BOOTSTRAP_DURATION

    missing_req, missing_opt = collect_deps(registry)
    screen = BootstrapScreen(missing_required=missing_req, missing_optional=missing_opt)

    scale = EMULATOR_SCALE if FLINT_TARGET == TARGET_EMULATOR else 1
    logical_w = caps.display_width  if caps else DISPLAY_WIDTH
    logical_h = caps.display_height if caps else DISPLAY_HEIGHT
    render_w = logical_w * scale
    render_h = logical_h * scale

    TARGET_FPS = 30
    frame_time = 1.0 / TARGET_FPS
    _warn_elapsed = 0.0
    _WARN_TIMEOUT = 5.0

    while not screen.done and not screen.aborted:
        t0 = time.monotonic()
        for inp in inputs:
            key = inp.get_key()
            if key:
                screen.on_key(key)
        # Auto-advance past the splash (headless) or dep-warning screens so
        # services can start without waiting for a human to press OK.
        if screen._elapsed >= BOOTSTRAP_DURATION:
            if HEADLESS:
                screen.on_key("OK")
            else:
                _warn_elapsed += frame_time
                if _warn_elapsed >= _WARN_TIMEOUT:
                    screen.on_key("OK")
                    _warn_elapsed = 0.0
        img = Image.new("RGB", (render_w, render_h))
        draw = ScaledDraw(img, scale=scale)
        from pixie.app_shell import LogicalImage
        render_img = LogicalImage(img, scale) if scale > 1 else img
        screen.render(draw, render_img)  # type: ignore[arg-type]
        display.show(img)
        screen.tick(frame_time)
        elapsed = time.monotonic() - t0
        sleep = frame_time - elapsed
        if sleep > 0:
            time.sleep(sleep)

    return not screen.aborted


def _run_loop(shell, display, inputs, screen_cast, caps=None) -> bool:
    shutdown = threading.Event()

    def _sigint(sig, frame):
        shell.exit()
        shutdown.set()

    signal.signal(signal.SIGINT, _sigint)
    signal.signal(signal.SIGTERM, _sigint)

    TARGET_FPS = 30
    frame_time = 1.0 / TARGET_FPS

    while not shutdown.is_set() and shell._running:
        t0 = time.monotonic()

        for inp in inputs:
            key = inp.get_key()
            if key:
                shell.on_key(key)

        if FLINT_TARGET == TARGET_EMULATOR and not HEADLESS:
            try:
                import pygame
                for event in pygame.event.get(pygame.QUIT):
                    shutdown.set()
            except Exception:
                pass

        img = shell.render()
        display.show(img)
        web_scale = caps.web_scale if caps is not None else 1
        if web_scale > 1 and screen_cast.has_clients():
            web_img = shell.render_web(web_scale)
            screen_cast.broadcast_sync(web_img)
        else:
            screen_cast.broadcast_sync(img)

        elapsed = time.monotonic() - t0
        sleep   = frame_time - elapsed
        if sleep > 0:
            time.sleep(sleep)
    return True


def main():
    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    screen_cast = ScreenCast()

    ctx      = build_context(screen_cast=screen_cast, remote_input=remote_input)
    registry = Registry()
    registry.discover("tools")

    caps    = ctx.hal.capabilities()
    display = _build_display(caps)
    inputs  = _build_inputs(remote_input)

    try:
        if not _run_bootstrap(display, inputs, registry, caps=caps):
            return

        shell    = Shell(ctx, registry)

        if FLINT_TARGET == TARGET_CARDPUTER:
            from flint.input.evdev_input import EvdevInput
            from flint.input.cardputer_nav_filter import CardputerNavFilter
            inputs = [
                CardputerNavFilter(inp, shell._app_shell.is_text_editing)
                if isinstance(inp, EvdevInput) else inp
                for inp in inputs
            ]

        ctx.registry = registry

        from flint.core.service_registry import ServiceRegistry
        ServiceRegistry.bind_status_icons(ctx.status_icons)
        ServiceRegistry.autostart_all(ctx)

        _run_loop(shell, display, inputs, screen_cast, caps=caps)

    except KeyboardInterrupt:
        pass
    finally:
        display.close()


if __name__ == "__main__":
    main()
