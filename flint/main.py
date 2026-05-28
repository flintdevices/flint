import os
import signal
import sys
import threading
import time

from flint.config import FLINT_TARGET, USE_MOCK_HAL, TARGET_EMULATOR, TARGET_CARDPUTER, TARGET_FLIPPERONE
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.shell.shell import Shell
from flint.web.screen_cast import ScreenCast


def build_context() -> FlintContext:
    hal = get_hal()
    return FlintContext(hal=hal)


def _build_display():
    if FLINT_TARGET == TARGET_FLIPPERONE:
        raise NotImplementedError("Flipper One target is not yet implemented")
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay()
    from flint.display.framebuffer import FramebufferDisplay
    return FramebufferDisplay()


def _build_inputs(remote_input):
    inputs = [remote_input]
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.input.keyboard_input import KeyboardInput
        inputs.append(KeyboardInput())
    else:
        try:
            from flint.input.evdev_input import EvdevInput
            inputs.append(EvdevInput())
        except Exception:
            pass
    return inputs


def _start_web_server(registry, remote_input, screen_cast, port=8080):
    import asyncio
    from flint.web.server import FlintWebServer

    async def _run():
        srv = FlintWebServer(
            registry=registry,
            remote_input=remote_input,
            port=port,
            screen_cast=screen_cast,
        )
        await srv.start()
        print(f"[web] server running on http://0.0.0.0:{srv.port}")
        await asyncio.Event().wait()

    def _thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_run())

    t = threading.Thread(target=_thread, daemon=True)
    t.start()


def main():
    ctx      = build_context()
    registry = Registry()
    registry.discover("tools")
    shell    = Shell(ctx, registry)

    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    inputs = _build_inputs(remote_input)
    screen_cast = ScreenCast()

    _start_web_server(registry, remote_input, screen_cast)

    display = _build_display()
    shutdown = threading.Event()

    def _sigint(sig, frame):
        shell.exit()
        shutdown.set()

    signal.signal(signal.SIGINT, _sigint)
    signal.signal(signal.SIGTERM, _sigint)

    TARGET_FPS  = 30
    CAST_FPS    = 10
    frame_time  = 1.0 / TARGET_FPS
    cast_every  = TARGET_FPS // CAST_FPS
    frame_count = 0

    try:
        while not shutdown.is_set() and shell._running:
            t0 = time.monotonic()

            for inp in inputs:
                key = inp.get_key()
                if key:
                    shell.on_key(key)

            if FLINT_TARGET == TARGET_EMULATOR:
                try:
                    import pygame
                    for event in pygame.event.get(pygame.QUIT):
                        shutdown.set()
                except Exception:
                    pass

            img = shell.render()
            display.show(img)

            frame_count += 1

            elapsed = time.monotonic() - t0
            sleep   = frame_time - elapsed
            if sleep > 0:
                time.sleep(sleep)
    finally:
        display.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
