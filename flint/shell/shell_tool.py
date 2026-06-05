from __future__ import annotations
import subprocess
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from flint.core.dependency import Dependency
from flint.ui.screens.param_screen import ParamScreen, ParamDef
from flint.ui.screens.output_screen import OutputScreen

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme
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

    # Populated from YAML at init time
    name: str = ""
    category: str = ""

    def __init__(self) -> None:
        self._param_screen: ParamScreen | None = None
        self._output_screens: list = []
        self._screen_idx: int = 0
        self._active: str = "PARAMS"
        self._proc: subprocess.Popen | None = None
        self._worker: threading.Thread | None = None
        # Eagerly load name/category/dependencies so registry validation works before init()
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
        data = self._load_yaml()
        self.name = data["name"]
        self.category = data["category"]
        binary = data["binary"]
        args_order = data.get("args_order", [])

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

        self._param_screen = ParamScreen(self.name, params, args_order=args_order, binary=binary)
        self._output_screens = []
        self._screen_idx = 0
        self._active = "PARAMS"

    def deinit(self, ctx: "FlintContext") -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.kill()
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=2.0)
        self._proc = None
        self._worker = None

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        if self._active == "PARAMS":
            if self._param_screen is None:
                return None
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

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme | None" = None) -> None:
        if self._active == "PARAMS" and self._param_screen is not None:
            self._param_screen.render(draw, img)
        elif self._active == "OUTPUT" and self._output_screens:
            self._output_screens[self._screen_idx].render(draw, img)

    def _start_run(self) -> None:
        assert self._param_screen is not None
        argv = self._param_screen.build_argv()
        self._output_screens = [OutputScreen(self.name, display_parser=self.display_parser)]
        self._screen_idx = 0
        self._active = "OUTPUT"

        def _run() -> None:
            try:
                self._proc = subprocess.Popen(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert self._proc.stdout is not None
                for line in iter(self._proc.stdout.readline, ""):
                    for screen in self._output_screens:
                        if hasattr(screen, "push_line"):
                            screen.push_line(line)
                self._proc.wait()
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(self._proc.returncode)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _kill_proc(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.kill()
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=1.0)
