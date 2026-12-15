from __future__ import annotations
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import yaml

from flint.core.dependency import Dependency
from flint.core.i18n import N_, tr
from pixie.screens.param_screen import ParamScreen, ParamDef  # noqa: F401 (re-export)
from pixie.screens.output_screen import OutputScreen

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider
    from flint.core.context import FlintContext


_yaml_cache: dict[str, dict] = {}


class ShellTool:
    """Base class for tools that wrap a Linux CLI binary.

    Subclasses must set:
        id        = "tool_id"
        tool_yaml = "path/to/tool.yaml"

    Optionally override:
        def display_parser(self, line: str) -> str | None: ...
    """
    id: str = ""
    tool_yaml: str = ""
    icon: str | None = None

    name: str = ""
    category: str = ""

    def __init__(self) -> None:
        self._param_screen: ParamScreen | None = None
        self._output_screens: list = []
        self._screen_idx: int = 0
        self._active: str = "PARAMS"
        self._worker: threading.Thread | None = None
        self._ctx: "FlintContext | None" = None
        self._killed: bool = False
        if self.tool_yaml and not self.name:
            try:
                data = self._load_yaml()
                self.name = data["name"]
                self.category = data["category"]
                if "binary" in data and not getattr(self.__class__, "dependencies", None):
                    self.dependencies = [Dependency(name=data["binary"], required=True)]
            except Exception:
                pass

    def display_parser(self, line: str) -> str | None:
        return line

    def _load_yaml(self) -> dict:
        key = self.tool_yaml
        if key not in _yaml_cache:
            path = Path(key)
            if not path.is_absolute():
                path = Path(__file__).parent.parent.parent / key
            with open(path) as f:
                _yaml_cache[key] = yaml.safe_load(f)
        return _yaml_cache[key]

    def init(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        data = self._load_yaml()
        self.name = N_(data["name"])
        self.category = N_(data["category"])
        binary = data["binary"]
        args_order = data.get("args_order", [])

        params = self.cli_param_defs(ctx)
        # Translate at the point of use (not in the YAML cache, not in the CLI
        # schema) so a language switch applies on the next init().
        for p in params:
            p.label = tr(p.label)
            p.description = tr(p.description) if p.description else p.description

        has_keyboard = getattr(ctx.capabilities, "has_keyboard", True)
        self._param_screen = ParamScreen(self.name, params, args_order=args_order, binary=binary, has_keyboard=has_keyboard)
        self._output_screens = []
        self._screen_idx = 0
        self._active = "PARAMS"

    def cli_param_defs(self, ctx: "FlintContext") -> list[ParamDef]:
        """Return this tool's ParamDefs computed from YAML, with iface choices resolved.

        Side-effect free — safe to call on this (registry-singleton) tool instance
        from the CLI dispatcher without disturbing its on-device UI state.
        """
        data = self._load_yaml()
        params = [
            ParamDef(
                key=k,
                label=meta["label"],
                type=meta["type"],
                default=meta["default"],
                required=meta.get("required", False),
                min=meta.get("min"),
                max=meta.get("max"),
                choices=list(meta.get("choices", [])),
                description=meta.get("description", ""),
                flags=list(meta.get("flags", [])),
            )
            for k, meta in data.get("params", {}).items()
        ]

        ifaces = ctx.hal.sys_net_interfaces()
        for p in params:
            if p.type == "iface":
                p.choices = ifaces
                if ifaces and p.default == "":
                    p.default = ifaces[0]

        return params

    def deinit(self, ctx: "FlintContext") -> None:
        self._killed = True
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=2.0)
        self._worker = None

    def is_text_editing(self, ctx) -> bool:
        if self._active == "PARAMS" and self._param_screen is not None:
            return self._param_screen.is_text_editing()
        return False

    def on_key(self, ctx: "FlintContext", key: str) -> str | tuple | None:
        if self._active == "PARAMS":
            if self._param_screen is None:
                return None
            result = self._param_screen.on_key(key)
            if isinstance(result, tuple):
                return result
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

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: "ThemeProvider | None" = None) -> None:
        if self._active == "PARAMS" and self._param_screen is not None:
            self._param_screen.render(draw, img, theme)
        elif self._active == "OUTPUT" and self._output_screens:
            self._output_screens[self._screen_idx].render(draw, img, theme)

    def _build_argv(self) -> list[str]:
        """Return the argv to execute. Override instead of _start_run when only the argv differs."""
        assert self._param_screen is not None
        return self._param_screen.build_argv()

    def _build_output_screens(self) -> list:
        """Return the list of output screens to display. Override for rich-output tools."""
        return [OutputScreen(self.name, display_parser=self.display_parser)]

    def _run_argv(
        self,
        argv: list[str],
        screens: list | None = None,
        on_line: Callable[[str], None] | None = None,
    ) -> None:
        """Start the worker thread for the given argv.

        Args:
            argv: Command + arguments to execute.
            screens: Pre-built output screen list. When None, _build_output_screens() is called.
            on_line: Custom line callback. When None, each line is pushed to every screen that
                     exposes push_line(). Rich-output tools pass their own callback here to
                     feed a parser and update widgets without duplicating thread boilerplate.
        """
        assert self._ctx is not None
        ctx = self._ctx
        self._output_screens = screens if screens is not None else self._build_output_screens()
        self._screen_idx = 0
        self._active = "OUTPUT"
        self._killed = False

        _screens = self._output_screens

        def _default_on_line(line: str) -> None:
            for screen in _screens:
                if hasattr(screen, "push_line"):
                    screen.push_line(line)

        _on_line = on_line if on_line is not None else _default_on_line

        def _run() -> None:
            try:
                # Prefer injected ProcessRunner; fall back to direct HAL call
                runner = getattr(ctx, "process_runner", None)
                if runner is not None:
                    rc = runner.run(argv, _on_line, lambda: self._killed)
                else:
                    rc = ctx.hal.sys_spawn(argv, _on_line, lambda: self._killed)  # type: ignore[union-attr]
                for screen in _screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in _screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _make_run_config(
        self,
    ) -> tuple[list[str], list | None, Callable[[str], None] | None]:
        """Return (argv, screens, on_line) for _start_run.

        Override instead of _start_run when the tool needs a parser or rich screens.
        Returns screens=None to fall back to _build_output_screens().
        Returns on_line=None to use the default push_line behaviour.
        """
        return self._build_argv(), None, None

    def _start_run(self) -> None:
        assert self._param_screen is not None
        assert self._ctx is not None
        argv, screens, on_line = self._make_run_config()
        self._run_argv(argv, screens=screens, on_line=on_line)

    def _kill_proc(self) -> None:
        self._killed = True
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=1.0)
