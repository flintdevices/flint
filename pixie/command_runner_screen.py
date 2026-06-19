"""CommandRunnerScreen — a pixie-native replacement for the ShellTool pattern.

Drives ParamScreen + OutputScreen with an injected ProcessRunner instead of a
direct HAL ``sys_spawn`` call.  The Flint adapter wires a ProcessRunner backed
by ``hal.sys_spawn``; tests inject a MockProcessRunner.
"""
from __future__ import annotations

import threading
from typing import Callable, TYPE_CHECKING, Any

from pixie.screens.param_screen import ParamScreen, ParamDef
from pixie.screens.output_screen import OutputScreen
from pixie.process_runner import ProcessRunner

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


class CommandRunnerScreen:
    """Compound screen: param form → run → live output.

    Mirrors the ShellTool state machine but is owned by pixie and receives a
    ProcessRunner instead of reaching into the HAL directly.
    """

    def __init__(
        self,
        title: str,
        params: list[ParamDef],
        runner: ProcessRunner,
        args_order: list[str] | None = None,
        binary: str = "",
        display_parser: Callable[[str], str | None] | None = None,
    ) -> None:
        self._param_screen = ParamScreen(title, params, args_order=args_order, binary=binary)
        self._output_screens: list[OutputScreen] = []
        self._screen_idx = 0
        self._active: str = "PARAMS"
        self._worker: threading.Thread | None = None
        self._runner = runner
        self._killed = False
        self._display_parser = display_parser

    @property
    def module_name(self) -> str:
        return self._param_screen.module_name

    def is_text_editing(self) -> bool:
        if self._active == "PARAMS":
            return self._param_screen.is_text_editing()
        return False

    def on_key(self, key: str) -> str | None:
        if self._active == "PARAMS":
            result = self._param_screen.on_key(key)
            if result == "RUN":
                self._start_run()
            elif result == "BACK":
                return "BACK"
        elif self._active == "OUTPUT":
            if not self._output_screens:
                return None
            if key in ("LEFT", "RIGHT"):
                n = len(self._output_screens)
                if n > 1:
                    delta = 1 if key == "RIGHT" else -1
                    self._screen_idx = (self._screen_idx + delta) % n
                return None
            result = self._output_screens[self._screen_idx].on_key(key)
            if result == "BACK":
                self._kill_proc()
                self._active = "PARAMS"
        return None

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: Any = None) -> None:
        if self._active == "PARAMS":
            self._param_screen.render(draw, img, theme)
        elif self._active == "OUTPUT" and self._output_screens:
            self._output_screens[self._screen_idx].render(draw, img, theme)

    def _start_run(self) -> None:
        argv = self._param_screen.build_argv()
        self._output_screens = [OutputScreen(self.module_name, display_parser=self._display_parser)]
        self._screen_idx = 0
        self._active = "OUTPUT"
        self._killed = False

        def _run() -> None:
            screens = self._output_screens

            def on_line(line: str) -> None:
                for screen in screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(line)

            try:
                rc = self._runner.run(argv, on_line, lambda: self._killed)
                for screen in screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _kill_proc(self) -> None:
        self._killed = True
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=1.0)
