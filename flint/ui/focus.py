from __future__ import annotations


class FocusRing:
    """Pure-state focus tracker for screens with multiple interactive elements.

    Usage in a tool:
        def __init__(self):
            self._focus = FocusRing(3)  # 3 focusable items

        def on_key(self, ctx, key):
            if self._focus.wrap(key):
                return  # UP/DOWN consumed by focus ring
            # Dispatch remaining keys to the focused item
            idx = self._focus.index
            if idx == 0:
                self._field_a.on_key(key)
            elif idx == 1:
                self._field_b.on_key(key)
            elif idx == 2:
                if self._btn.on_key(key):
                    self._submit()
    """

    def __init__(self, count: int, initial: int = 0) -> None:
        if count < 1:
            raise ValueError("FocusRing requires at least one item")
        self._count = count
        self._index = max(0, min(initial, count - 1))

    @property
    def index(self) -> int:
        return self._index

    def is_focused(self, index: int) -> bool:
        return self._index == index

    def move_next(self) -> None:
        """Move focus to the next item (wraps around)."""
        self._index = (self._index + 1) % self._count

    def move_prev(self) -> None:
        """Move focus to the previous item (wraps around)."""
        self._index = (self._index - 1) % self._count

    def select(self, index: int) -> None:
        self._index = max(0, min(index, self._count - 1))

    def wrap(self, key: str) -> bool:
        """Handle UP/DOWN navigation. Returns True if the key was consumed."""
        if key == "DOWN":
            self.move_next()
            return True
        if key == "UP":
            self.move_prev()
            return True
        return False
