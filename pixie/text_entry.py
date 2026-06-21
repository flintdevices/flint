from __future__ import annotations

from typing import Callable


def open_text_entry(
    title: str,
    initial: str,
    on_submit: Callable[[str], None],
    has_keyboard: bool,
    context: str = "",
) -> tuple | None:
    """Return ("PUSH", VirtualKeyboardScreen) when no keyboard, else None.

    Callers open a StringEditor inline when None is returned.
    When a tuple is returned, propagate it up to AppShell.on_key.
    """
    if has_keyboard:
        return None
    from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen
    return ("PUSH", VirtualKeyboardScreen(
        title=title,
        initial=initial,
        on_submit=on_submit,
        context=context,
        module_name=context,
    ))
