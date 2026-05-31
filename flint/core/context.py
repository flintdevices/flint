from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.hal.capabilities import DeviceCapabilities
    from flint.input.remote_input import RemoteInput
    from flint.web.screen_cast import ScreenCast
    from flint.ui.theme import Theme as ThemeType


@dataclass
class FlintContext:
    hal: "FlintHAL"
    tool_id: str = ""
    _extra: dict = field(default_factory=dict)
    screen_cast: Optional["ScreenCast"] = None
    remote_input: Optional["RemoteInput"] = None
    theme: "ThemeType" = field(default_factory=lambda: _default_theme())
    status_icons: list = field(default_factory=list)

    @property
    def capabilities(self) -> "DeviceCapabilities":
        return self.hal.capabilities()


def _default_theme() -> "ThemeType":
    from flint.ui.theme import Theme
    return Theme()
