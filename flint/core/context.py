from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.hal.capabilities import DeviceCapabilities
    from flint.hal.boards.profile import BoardProfile
    from flint.input.remote_input import RemoteInput
    from flint.web.screen_cast import ScreenCast
    from flint.ui.theme import Theme as ThemeType
    from flint.ui.nav_stack import NavStack
    from flint.core.registry import Registry


@dataclass
class FlintContext:
    hal: "FlintHAL"
    tool_id: str = ""
    _extra: dict = field(default_factory=dict)
    screen_cast: Optional["ScreenCast"] = None
    remote_input: Optional["RemoteInput"] = None
    registry: Optional["Registry"] = None
    theme: "ThemeType" = field(default_factory=lambda: _default_theme())
    status_icons: list = field(default_factory=list)
    nav: Optional["NavStack"] = None
    profile: Optional["BoardProfile"] = None

    @property
    def capabilities(self) -> "DeviceCapabilities":
        return self.hal.capabilities()


def _default_theme() -> "ThemeType":
    from flint.ui.theme import Theme
    return Theme()
