import signal
import sys
import threading
import time

from flint.config import FLINT_TARGET, TARGET_EMULATOR, TARGET_FLIPPERONE, WEB_AUTO, HEADLESS
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.shell.shell import Shell
from flint.web.screen_cast import ScreenCast


def build_context(screen_cast=None, remote_input=None) -> FlintContext:
    hal = get_hal()
    return FlintContext(hal=hal, screen_cast=screen_cast, remote_input=remote_input)


def _build_display():
    if HEADLESS:
        from flint.display.null_display import NullDisplay
        return NullDisplay()
    if FLINT_TARGET == TARGET_FLIPPERONE:
        raise NotImplementedError("Flipper One target is not yet implemented")
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay()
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



def main():
    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    screen_cast = ScreenCast()

    ctx      = build_context(screen_cast=screen_cast, remote_input=remote_input)
    registry = Registry()
    registry.discover("tools")
    shell    = Shell(ctx, registry)

    if WEB_AUTO:
        from flint.web.autostart import start as web_start
        web_start(registry, screen_cast, remote_input)

    inputs = _build_inputs(remote_input)

    display = _build_display()
    shutdown = threading.Event()

    def _sigint(sig, frame):
        shell.exit()
        shutdown.set()

    signal.signal(signal.SIGINT, _sigint)
    signal.signal(signal.SIGTERM, _sigint)

    TARGET_FPS = 30
    frame_time = 1.0 / TARGET_FPS

    try:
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
    finally:
        display.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
