from __future__ import annotations


class NavigationMixin:
    """Mixin that manages a view stack for tools with internal navigation.

    Call _nav_init(root) from init(). Use _nav_push/_nav_pop in on_key.
    Return the result of _nav_pop() directly — it returns "BACK" when the
    stack drains to root (exits the tool) and None otherwise (stays in tool).
    """

    def _nav_init(self, root: str) -> None:
        self._nav_stack: list[str] = [root]

    def _nav_push(self, view: str) -> None:
        if not hasattr(self, "_nav_stack"):
            self._nav_stack = []
        self._nav_stack.append(view)

    def _nav_pop(self) -> str | None:
        if not hasattr(self, "_nav_stack") or len(self._nav_stack) <= 1:
            return "BACK"
        self._nav_stack.pop()
        return None

    @property
    def current_view(self) -> str:
        if not hasattr(self, "_nav_stack") or not self._nav_stack:
            return ""
        return self._nav_stack[-1]
