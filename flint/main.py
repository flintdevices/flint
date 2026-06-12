import signal
import threading
import time

from flint.config import FLINT_TARGET, TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_FLIPPERONE, WEB_AUTO, HEADLESS, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.context import FlintContext
from flint.core.dependency import collect_deps
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.shell.shell import Shell
from flint.web.screen_cast import ScreenCast


def build_context(screen_cast=None, remote_input=None) -> FlintContext:
    hal = get_hal()
    return FlintContext(hal=hal, screen_cast=screen_cast, remote_input=remote_input)


def _build_display():
    import os
    if HEADLESS:
        from flint.display.null_display import NullDisplay
        return NullDisplay()
    if FLINT_TARGET == TARGET_FLIPPERONE:
        raise NotImplementedError("Flipper One target is not yet implemented")
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay()
    if os.environ.get("WAYLAND_DISPLAY"):
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        return WaylandSDLDisplay()
    from flint.display.framebuffer import FramebufferDisplay
    return FramebufferDisplay()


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



def _run_bootstrap(display, inputs, registry) -> bool:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.screens.bootstrap_screen import BootstrapScreen, BOOTSTRAP_DURATION

    missing_req, missing_opt = collect_deps(registry)
    screen = BootstrapScreen(missing_required=missing_req, missing_optional=missing_opt)

    TARGET_FPS = 30
    frame_time = 1.0 / TARGET_FPS

    while not screen.done and not screen.aborted:
        t0 = time.monotonic()
        for inp in inputs:
            key = inp.get_key()
            if key:
                screen.on_key(key)
        # In headless mode, auto-advance past dependency warnings so the web
        # server can start without waiting for a human to press OK.
        if HEADLESS and screen._elapsed >= BOOTSTRAP_DURATION:
            screen.on_key("OK")
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)
        screen.render(draw, img)
        display.show(img)
        screen.tick(frame_time)
        elapsed = time.monotonic() - t0
        sleep = frame_time - elapsed
        if sleep > 0:
            time.sleep(sleep)

    return not screen.aborted


def main():
    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    screen_cast = ScreenCast()

    ctx      = build_context(screen_cast=screen_cast, remote_input=remote_input)
    registry = Registry()
    registry.discover("tools")

    display = _build_display()
    inputs  = _build_inputs(remote_input)

    try:
        if not _run_bootstrap(display, inputs, registry):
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

        from flint.web.runtime import RUNTIME
        RUNTIME.bind_status_icons(ctx.status_icons)  # globe icon reflects server state

        from flint.ble.findmy_runtime import FINDMY_RUNTIME
        FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)

        web_auto = WEB_AUTO
        if not web_auto:
            # Persisted on-device toggle (set from the Web Server tool screen).
            try:
                web_auto = ctx.hal.storage_get(None, "web_server", "autostart") == "1"
            except Exception:
                web_auto = False
        if web_auto:
            from flint.web.autostart import start as web_start
            web_start(registry, screen_cast, remote_input, hal=ctx.hal)

        try:
            _beacon_auto = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
        except Exception:
            _beacon_auto = False
        if _beacon_auto:
            from flint.ble.findmy_autostart import start as findmy_start
            findmy_start(ctx.hal)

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
            screen_cast.broadcast_sync(img)

            elapsed = time.monotonic() - t0
            sleep   = frame_time - elapsed
            if sleep > 0:
                time.sleep(sleep)
    except KeyboardInterrupt:
        pass
    finally:
        display.close()


if __name__ == "__main__":
    main()
