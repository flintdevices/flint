from __future__ import annotations

_CHARS = " abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_/:?@#%&*()=+[]{}<>,;\"'|\\^~`"


class StringEditor:
    """Reusable in-place string editor for small-screen navigation."""

    def __init__(self, initial: str) -> None:
        self._original = initial
        self._chars = list(initial)
        self._cursor = len(self._chars)

    @property
    def value(self) -> str:
        return "".join(self._chars)

    @property
    def cursor(self) -> int:
        return self._cursor

    @property
    def display(self) -> str:
        s = "".join(self._chars)
        return s[: self._cursor] + "_" + s[self._cursor :]

    def on_key(self, key: str) -> bool | None:
        if key == "OK":
            return True
        if key == "BACK":
            self._chars = list(self._original)
            self._cursor = len(self._chars)
            return False
        if key == "BACKSPACE":
            if self._cursor > 0:
                self._chars.pop(self._cursor - 1)
                self._cursor -= 1
        elif key == "LEFT":
            self._cursor = max(0, self._cursor - 1)
        elif key == "RIGHT":
            self._cursor = min(len(self._chars), self._cursor + 1)
        elif key == "UP":
            if self._cursor < len(self._chars):
                ch = self._chars[self._cursor]
                idx = _CHARS.find(ch)
                self._chars[self._cursor] = _CHARS[(idx + 1) % len(_CHARS)]
            else:
                self._chars.append(_CHARS[0])
                self._cursor += 1
        elif key == "DOWN":
            if self._cursor < len(self._chars):
                ch = self._chars[self._cursor]
                idx = _CHARS.find(ch)
                self._chars[self._cursor] = _CHARS[(idx - 1) % len(_CHARS)]
        elif len(key) == 1 and key.isprintable():
            self._chars.insert(self._cursor, key)
            self._cursor += 1
        return None
