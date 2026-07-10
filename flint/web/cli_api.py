from __future__ import annotations

import asyncio
import json
import threading
from typing import TYPE_CHECKING, Callable

from flint.shell.shell_tool import ShellTool
from pixie.param_validation import validate_params
from pixie.screens.param_screen import build_argv as _build_argv

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.core.registry import Registry


class NotCliCapableError(Exception):
    def __init__(self, tool_id: str) -> None:
        super().__init__(f"tool '{tool_id}' has no CLI support yet")
        self.tool_id = tool_id


class ToolBusyError(Exception):
    def __init__(self, tool_id: str) -> None:
        super().__init__(f"tool '{tool_id}' is already running")
        self.tool_id = tool_id


class InvalidParamsError(Exception):
    def __init__(self, field: str) -> None:
        super().__init__(f"invalid value for parameter '{field}'")
        self.field = field


def _param_def_json(p) -> dict:
    return {
        "key": p.key,
        "label": p.label,
        "type": p.type,
        "default": p.default,
        "required": p.required,
        "min": p.min,
        "max": p.max,
        "choices": p.choices,
        "description": p.description,
    }


class CliDispatcher:
    def __init__(self, registry: "Registry", ctx: "FlintContext") -> None:
        self._registry = registry
        self._ctx = ctx
        self._track2_runs: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    def _params_for(self, tool) -> list | None:
        if isinstance(tool, ShellTool):
            return tool.cli_param_defs(self._ctx)
        cli_run = getattr(tool, "cli_run", None)
        if cli_run is None:
            return None
        return list(getattr(tool, "cli_params", []))

    def list_schemas(self, include_shell: bool = False) -> list[dict]:
        out = []
        for tool in self._registry.all():
            if isinstance(tool, ShellTool) and not include_shell:
                continue
            params = self._params_for(tool)
            if params is None:
                continue
            out.append({"id": tool.id, "params": [_param_def_json(p) for p in params]})
        return out

    def get_schema(self, tool_id: str) -> dict:
        tool = self._registry.get(tool_id)
        if tool is None:
            raise NotCliCapableError(tool_id)
        params = self._params_for(tool)
        if params is None:
            raise NotCliCapableError(tool_id)
        return {"id": tool.id, "params": [_param_def_json(p) for p in params]}

    def _resolve_values(self, params: list, args: dict) -> dict:
        values = {p.key: p.default for p in params}
        for k, v in args.items():
            if k in values:
                values[k] = v
        bad = validate_params(params, values)
        if bad is not None:
            raise InvalidParamsError(bad)
        return values

    def start_run(
        self,
        tool_id: str,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        tool = self._registry.get(tool_id)
        if tool is None:
            raise NotCliCapableError(tool_id)

        if isinstance(tool, ShellTool):
            self._start_shell_tool(tool, args, emit)
            return

        cli_run = getattr(tool, "cli_run", None)
        if cli_run is None:
            raise NotCliCapableError(tool_id)
        self._start_track2(tool_id, cli_run, args, emit, should_stop)

    def stop_run(self, tool_id: str) -> None:
        tool = self._registry.get(tool_id)
        if isinstance(tool, ShellTool):
            tool._kill_proc()

    def _start_shell_tool(self, tool: ShellTool, args: dict, emit: Callable[[dict], None]) -> None:
        if tool._worker is not None and tool._worker.is_alive():
            raise ToolBusyError(tool.id)

        params = tool.cli_param_defs(self._ctx)
        data = tool._load_yaml()
        values = self._resolve_values(params, args)
        argv = _build_argv(params, values, data.get("args_order", []), data["binary"])

        tool._killed = False

        def _on_line(line: str) -> None:
            emit({"type": "line", "text": line})

        def _run() -> None:
            try:
                runner = getattr(self._ctx, "process_runner", None)
                if runner is not None:
                    rc = runner.run(argv, _on_line, lambda: tool._killed)
                else:
                    rc = self._ctx.hal.sys_spawn(argv, _on_line, lambda: tool._killed)
            except Exception as e:
                emit({"type": "line", "text": f"error: {e}"})
                rc = 1
            emit({"type": "exit", "code": rc})

        tool._worker = threading.Thread(target=_run, daemon=True)
        tool._worker.start()

    def _start_track2(
        self,
        tool_id: str,
        cli_run: Callable,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        with self._lock:
            existing = self._track2_runs.get(tool_id)
            if existing is not None and existing.is_alive():
                raise ToolBusyError(tool_id)

            def _run() -> None:
                code = 0
                try:
                    cli_run(self._ctx, args, emit, should_stop)
                except Exception as e:
                    emit({"type": "line", "text": f"error: {e}"})
                    code = 1
                emit({"type": "exit", "code": code})

            t = threading.Thread(target=_run, daemon=True)
            self._track2_runs[tool_id] = t
            t.start()


class CliSession:
    """Bridges a CliDispatcher run (worker thread) to one WebSocket connection."""

    def __init__(self, dispatcher: CliDispatcher, ws) -> None:
        self._dispatcher = dispatcher
        self._ws = ws
        self._stopped = threading.Event()

    async def run(self, tool_id: str, args: dict) -> None:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def emit(event: dict) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, event)

        try:
            self._dispatcher.start_run(tool_id, args, emit, self._stopped.is_set)
        except NotCliCapableError:
            await self._ws.send(json.dumps({"type": "error", "error": "not_cli_capable"}))
            return
        except ToolBusyError:
            await self._ws.send(json.dumps({"type": "error", "error": "tool_busy"}))
            return
        except InvalidParamsError as e:
            await self._ws.send(json.dumps({"type": "error", "error": "invalid_params", "field": e.field}))
            return

        reader_task = asyncio.create_task(self._watch_for_stop(tool_id))
        try:
            while True:
                event = await queue.get()
                await self._ws.send(json.dumps(event))
                if event.get("type") == "exit":
                    break
        finally:
            reader_task.cancel()
            try:
                await reader_task
            except asyncio.CancelledError:
                pass

    async def _watch_for_stop(self, tool_id: str) -> None:
        loop = asyncio.get_running_loop()
        try:
            async for msg in self._ws:
                if isinstance(msg, str):
                    try:
                        payload = json.loads(msg)
                    except ValueError:
                        continue
                    if payload.get("type") == "stop":
                        self._stopped.set()
                        await loop.run_in_executor(None, self._dispatcher.stop_run, tool_id)
        except Exception:
            pass
        finally:
            self._stopped.set()
            # stop_run() may block on Thread.join() (ShellTool._kill_proc) while
            # the underlying process exits — run off-thread so it never stalls
            # the shared server event loop (screen cast, other WS sessions).
            await loop.run_in_executor(None, self._dispatcher.stop_run, tool_id)
