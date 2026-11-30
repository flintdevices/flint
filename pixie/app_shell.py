from __future__ import annotations
from typing import TYPE_CHECKING, Callable

from PIL import Image, ImageDraw

from pixie.status_bar import StatusBar

if TYPE_CHECKING:
    from pixie.capabilities import Capabilities
    from pixie.nav_stack import NavStack
    from pixie.render_target import RenderTarget
    from pixie.status_provider import StatusProvider
    from pixie.theme_provider import ThemeProvider


def _default_draw_factory(img: Image.Image) -> "RenderTarget":
    """Wrap a PIL ImageDraw as a RenderTarget-compatible object."""
    d = ImageDraw.Draw(img)
    return d  # type: ignore[return-value]  # PIL Draw satisfies the protocol structurally


class LogicalImage:
    """Thin proxy around a physical PIL Image that reports *logical* dimensions.

    When render_scale > 1 (emulator HiDPI), the physical canvas is larger than
    the logical coordinate space.  Screens must see logical dimensions so their
    layout math (``img.width - 4``, ``img.height - HINT_H``, etc.) stays
    correct.  ScaledDraw then maps those logical coordinates onto the physical
    canvas.

    Overlay compositing (``Image.new("RGBA", img.size, …)`` + ``img.paste()``)
    is handled transparently: the overlay is created at logical size and scaled
    up before being pasted onto the physical image.
    """

    def __init__(self, physical: Image.Image, scale: int) -> None:
        self._physical = physical
        self._scale = scale

    # --- Logical dimension properties consumed by screen layout code ---

    @property
    def width(self) -> int:
        return self._physical.width // self._scale

    @property
    def height(self) -> int:
        return self._physical.height // self._scale

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    @property
    def mode(self) -> str:
        return self._physical.mode

    # --- Paste: scale the overlay to physical size before compositing ---

    def paste(
        self,
        im: Image.Image,
        box: tuple[int, int] | None = None,
        mask: Image.Image | None = None,
    ) -> None:
        s = self._scale
        if s > 1:
            new_w = im.width * s
            new_h = im.height * s
            resample = Image.Resampling.LANCZOS
            im = im.resize((new_w, new_h), resample)
            if mask is not None:
                mask = mask.resize((new_w, new_h), resample)
            if box is not None:
                box = (box[0] * s, box[1] * s)
        self._physical.paste(im, box, mask)  # type: ignore[arg-type]

    # --- Delegate everything else to the physical image ---

    def __getattr__(self, name: str) -> object:
        return getattr(self._physical, name)


class AppShell:
    def __init__(
        self,
        stack: "NavStack",
        theme: "ThemeProvider",
        status: "StatusProvider",
        caps: "Capabilities",
        draw_factory: Callable[[Image.Image], "RenderTarget"] | None = None,
        render_scale: int = 1,
    ) -> None:
        self._stack = stack
        self._theme = theme
        self._status = status
        self._caps = caps
        self._draw_factory = draw_factory or _default_draw_factory
        self._render_scale = render_scale
        self._status_bar = StatusBar()

    def is_text_editing(self) -> bool:
        top = self._stack.top()
        fn = getattr(top, "is_text_editing", None)
        return callable(fn) and bool(fn())

    def on_key(self, key: str) -> str | None:
        top = self._stack.top()
        if top is not None:
            result = top.on_key(key)
            if isinstance(result, tuple) and result[0] == "PUSH":
                self._stack.push(result[1])
            elif result == "BACK" and self._stack.depth() > 1:
                screen = self._stack.pop()
                if screen is not None and hasattr(screen, "destroy"):
                    screen.destroy()
            elif result == "RELOAD":
                return "RELOAD"
            elif result == "QUIT":
                return "QUIT"
        return None

    def render(
        self,
        scale: int | None = None,
        draw_factory: "Callable[[Image.Image], RenderTarget] | None" = None,
    ) -> Image.Image:
        effective_scale = scale if scale is not None else self._render_scale
        effective_factory = draw_factory if draw_factory is not None else self._draw_factory
        theme = self._theme
        logical_w = self._caps.display_width
        logical_h = self._caps.display_height
        physical = Image.new(
            "RGB",
            (logical_w * effective_scale, logical_h * effective_scale),
        )

        draw = effective_factory(physical)

        draw.rectangle([0, 0, logical_w, logical_h], fill=theme.bg)

        img: "Image.Image | LogicalImage" = (
            LogicalImage(physical, effective_scale)
            if effective_scale > 1
            else physical
        )

        screen = self._stack.top()
        if screen:
            screen.render(draw, img, theme)  # type: ignore[arg-type]

        module_name = screen.module_name if screen else "FLINT"
        battery = self._status.battery
        time_str = self._status.time_str
        icons = self._status.status_icons

        self._status_bar.render(
            draw, img, theme,  # type: ignore[arg-type]
            time_str=time_str,
            battery=battery,
            module_name=module_name,
            status_icons=list(icons),
            help_hint=bool(getattr(screen, "has_help", False)),
            charging=self._status.charging,
        )

        return physical
