from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.ui.screen import Screen


class NavStack:
    def __init__(self) -> None:
        self._stack: list["Screen"] = []

    def push(self, screen: "Screen") -> None:
        self._stack.append(screen)

    def pop(self) -> "Screen | None":
        if not self._stack:
            return None
        return self._stack.pop()

    def top(self) -> "Screen | None":
        if not self._stack:
            return None
        return self._stack[-1]

    def depth(self) -> int:
        return len(self._stack)
