from __future__ import annotations
from typing import Callable, Protocol


class ProcessRunner(Protocol):
    def run(
        self,
        argv: list[str],
        on_line: Callable[[str], None],
        is_killed: Callable[[], bool],
    ) -> int: ...


class MockProcessRunner:
    def run(
        self,
        argv: list[str],
        on_line: Callable[[str], None],
        is_killed: Callable[[], bool],
    ) -> int:
        if is_killed():
            return 1
        on_line("mock output")
        return 0
