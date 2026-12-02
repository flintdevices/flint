import signal
import threading
import time

from flint.config import FLINT_TARGET, TARGET_EMULATOR, HEADLESS, DISPLAY_WIDTH, DISPLAY_HEIGHT, EMULATOR_SCALE, TARGET_FPS
from flint.core.context import FlintContext
from flint.core.dependency import collect_deps
from flint.core.registry import Registry
from flint.frame_pacer import FramePacer
from flint.hal.factory import get_hal
from flint.shell.shell import Shell
from flint.web.screen_cast import ScreenCast


def build_context(screen_cast=None, remote_input=None) -> FlintContext:
    hal = get_hal()
    from flint.hal.boards import select_board
    try:
        profile = select_board(FLINT_TARGET)
    except ValueError:
        profile = None
    return FlintContext(
        hal=hal, screen_cast=screen_cast, remote_input=remote_input, profile=profile
    )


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
    from flint.ui.screens.bootstrap_screen import BootstrapScreen

    missing_req, missing_opt = collect_deps(registry)
    screen = BootstrapScreen(missing_required=missing_req, missing_optional=missing_opt)

    scale = EMULATOR_SCALE if FLINT_TARGET == TARGET_EMULATOR else 1
    logical_w = caps.display_width  if caps else DISPLAY_WIDTH
    logical_h = caps.display_height if caps else DISPLAY_HEIGHT
    render_w = logical_w * scale
    render_h = logical_h * scale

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
        if screen.splash_done:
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


_INPUT_POLL_S = 0.01  # how often input is polled between frames


def _run_loop(shell, display, inputs, screen_cast, ctx=None) -> bool:
    from flint.display.pygame_display import PygameDisplay
    shutdown = threading.Event()

    def _sigint(sig, frame):
        shell.exit()
        shutdown.set()

    signal.signal(signal.SIGINT, _sigint)
    signal.signal(signal.SIGTERM, _sigint)

    pacer = FramePacer(TARGET_FPS)
    previous_frame: "bytes | None" = None

    while not shutdown.is_set() and shell._running:
        # Input is polled every _INPUT_POLL_S regardless of the frame rate, so a
        # key press is never delayed by a low rate (idle mode, ctx.ui_fps_cap).
        for inp in inputs:
            key = inp.get_key()
            if key:
                shell.on_key(key)
                pacer.key_seen()

        if isinstance(display, PygameDisplay) and not HEADLESS:
            if not display.pump_events():
                shutdown.set()

        if not pacer.due(getattr(ctx, "ui_fps_cap", None)):
            time.sleep(_INPUT_POLL_S)
            continue

        img = shell.render()
        display.show(img)
        # Web-cast resolution is driven by what connected browsers actually
        # need (their real CSS size × devicePixelRatio), not by the physical
        # display's own configuration — this lets ScaledDraw render crisp
        # text at the target size instead of the browser NEAREST-upscaling
        # a low-res frame.
        render_scale = screen_cast.max_scale()
        if render_scale > 1:
            web_img = shell.render_web(render_scale)
            screen_cast.broadcast_sync(web_img, render_scale)
        else:
            screen_cast.broadcast_sync(img)

        frame = img.tobytes()
        pacer.frame_rendered(changed=frame != previous_frame)
        previous_frame = frame
    return True


def select_nav_filter(target: str, source, is_text_editing):
    """Pick the right board-specific nav filter for *target*.

    Defaults to CardputerNavFilter for every target except flipperone, since
    that's today's only board with a different physical button layout
    (no printable-key matrix, no is_text_editing gate needed there).
    """
    from flint.config import TARGET_FLIPPERONE
    if target == TARGET_FLIPPERONE:
        from flint.input.flipper_nav_filter import FlipperNavFilter
        return FlipperNavFilter(source)
    from flint.input.cardputer_nav_filter import CardputerNavFilter
    return CardputerNavFilter(source, is_text_editing)


def main():
    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    screen_cast = ScreenCast()

    ctx      = build_context(screen_cast=screen_cast, remote_input=remote_input)
    registry = Registry()
    registry.discover("tools")

    from flint.display.factory import build_display
    caps    = ctx.hal.capabilities()
    display = build_display(caps)
    inputs  = _build_inputs(remote_input)

    try:
        if not _run_bootstrap(display, inputs, registry, caps=caps):
            return

        shell    = Shell(ctx, registry)

        # Shortcut keys / action slots are remapped on every target and every
        # source, so the emulator and the web remote behave like the device
        # (ADR-0022; Flipper One gets its own filter, see select_nav_filter).
        inputs = [
            select_nav_filter(FLINT_TARGET, inp, shell._app_shell.is_text_editing)
            for inp in inputs
        ]

        ctx.registry = registry

        from flint.core.service_registry import ServiceRegistry
        ServiceRegistry.bind_status_icons(ctx.status_icons)
        ServiceRegistry.autostart_all(ctx)

        _run_loop(shell, display, inputs, screen_cast, ctx)

    except KeyboardInterrupt:
        pass
    finally:
        display.close()


if __name__ == "__main__":
    main()
