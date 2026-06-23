from __future__ import annotations

_message: str | None = None


def post(source: str, message: str) -> None:
    global _message
    _message = f"{source}: {message}"


def latest() -> str | None:
    return _message


def clear() -> None:
    global _message
    _message = None
