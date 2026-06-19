from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pixie.screen import Screen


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

    def breadcrumb(self) -> list[str]:
        """Return module_name of each screen in stack order (bottom to top)."""
        return [
            s.module_name
            for s in self._stack
            if hasattr(s, "module_name") and s.module_name
        ]
