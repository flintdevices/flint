from __future__ import annotations
from typing import Protocol, runtime_checkable


@runtime_checkable
class Capabilities(Protocol):
    @property
    def has_keyboard(self) -> bool: ...
    @property
    def display_width(self) -> int: ...
    @property
    def display_height(self) -> int: ...
    @property
    def has_dpad(self) -> bool: ...
    @property
    def soft_key_count(self) -> int: ...


class MockCapabilities:
    def __init__(
        self,
        has_keyboard: bool = True,
        display_width: int = 320,
        display_height: int = 170,
        has_dpad: bool = False,
        soft_key_count: int = 4,
    ) -> None:
        self._has_keyboard = has_keyboard
        self._display_width = display_width
        self._display_height = display_height
        self._has_dpad = has_dpad
        self._soft_key_count = soft_key_count

    @property
    def has_keyboard(self) -> bool:
        return self._has_keyboard

    @property
    def display_width(self) -> int:
        return self._display_width

    @property
    def display_height(self) -> int:
        return self._display_height

    @property
    def has_dpad(self) -> bool:
        return self._has_dpad

    @property
    def soft_key_count(self) -> int:
        return self._soft_key_count
