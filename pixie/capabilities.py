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
    @property
    def action_slot_centers(self) -> tuple[int, ...]: ...
    @property
    def action_slot_key_labels(self) -> tuple[str, ...]: ...


class MockCapabilities:
    def __init__(
        self,
        has_keyboard: bool = True,
        display_width: int = 320,
        display_height: int = 170,
        has_dpad: bool = False,
        soft_key_count: int = 4,
        action_slot_centers: tuple[int, ...] = (49, 105, 161, 217, 273),
        action_slot_key_labels: tuple[str, ...] = ("4", "5", "6", "7", "8"),
    ) -> None:
        self._has_keyboard = has_keyboard
        self._display_width = display_width
        self._display_height = display_height
        self._has_dpad = has_dpad
        self._soft_key_count = soft_key_count
        self._action_slot_centers = action_slot_centers
        self._action_slot_key_labels = action_slot_key_labels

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

    @property
    def action_slot_centers(self) -> tuple[int, ...]:
        return self._action_slot_centers

    @property
    def action_slot_key_labels(self) -> tuple[str, ...]:
        return self._action_slot_key_labels
