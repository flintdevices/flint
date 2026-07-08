# flint-cli

Command-line access to flint's tools over SSH/debug sessions, without touching the
on-device screen or keyboard. `flint-cli` is a client binary — it never opens its
own HAL, so it never contends for exclusive hardware (Wi-Fi interface mode, SPI
radios, GPIO) with the running `flint` process. It talks to an already-running
instance over HTTP/WebSocket.

## Requirements

- A `flint` process running with its web server enabled: `FLINT_WEB=1` (or
  `make run-web`). `flint-cli` fails fast if it can't reach `/api/cli/tools`.
- `flint-cli` on `PATH` — the console script is registered in `pyproject.toml`; run
  `pip install -e .` (or `make setup`) after pulling changes that touch it, since an
  existing editable install won't pick up a newly added entry point on its own.

## Usage

```bash
flint-cli login <username> <password>   # stores a token at ~/.config/flint/token
flint-cli tools                         # list CLI-capable tool ids
flint-cli dig --domain example.com --q_type A
flint-cli wifi_scan --iface wlan1 --json
```

Global flags (must precede the tool name): `--host`, `--port` (default
`127.0.0.1:8080`, overridable via `FLINT_CLI_HOST`/`FLINT_CLI_PORT`), `--json`
(emit raw NDJSON events instead of human-readable lines — for scripting or Claude
Code debug sessions).

Each tool's flags are generated dynamically from the server's schema
(`GET /api/cli/tools`) — nothing is hardcoded client-side. Run `flint-cli tools` to
see what's available; `flint-cli <tool_id>` with no flags runs it with defaults.

Boolean flags support both forms (`--verbose` / `--no-verbose`); omitting the flag
entirely defers to the tool's schema default rather than forcing it off.

## Auth

`flint-cli` reuses the web UI's `AuthManager` — same username/password/token setup,
same `Bearer <token>` scheme. One wrinkle: the `/api/auth/*` POST endpoints
(`setup`, `login`, `logout`) don't live on the main `--port` — that port is a raw
`websockets` server that can't read POST bodies. `flint-cli login` first fetches
`GET /api/auth/port` on the main port to discover the actual auth port, then POSTs
there (the same two-step dance `flint/web/static/login.html` does for the browser
login page). Initial username/password setup (`/api/auth/setup`) is done once via
the browser at `/login.html?setup=1`; `flint-cli login` is for obtaining a token
against credentials that already exist.

## Architecture

```
flint-cli (flint/cli/)                  flint process (flint/web/)
  main.py   — argparse, subcommands        server.py  — GET /api/cli/tools,
  client.py — HTTP/WS client (aiohttp)                  WS /ws/cli/<tool_id>
  format.py — NDJSON → human/--json        cli_api.py — CliDispatcher, CliSession
```

`flint-cli` itself (`flint/cli/`) is only the client half. The server half — schema
discovery, execution, and the two coverage tracks below — lives in
`flint/web/cli_api.py` (wired into `flint/web/server.py`), reusing code that
already existed for the on-device UI:

- `ShellTool.cli_param_defs()` (`flint/shell/shell_tool.py`) — same `ParamDef` list
  `init()` already builds for the on-device `ParamScreen`, including resolved
  `iface` choices.
- `build_argv()` (`pixie/screens/param_screen.py`) — extracted from
  `ParamScreen.build_argv()` into a pure function shared by the UI and the CLI.
- `validate_params()` (`pixie/param_validation.py`) — required-field and
  choices/enum validation, used only by the CLI path (there's no runtime
  enforcement of this on the on-device UI today).

### Two coverage tracks

**Track 1 — `ShellTool` subclasses, automatic.** Any tool wrapping a CLI binary via
YAML (`nmap`, `dig`, `ping`, ...) gets CLI support for free: the schema comes
straight from the YAML `params` dict, and the dispatcher builds `argv` and runs it
through `ctx.hal.sys_spawn` / an injected `ProcessRunner`, mutually exclusive with
an on-device run of the same tool (both share the tool instance's `_worker`/
`_killed` fields — `Registry` tools are singletons).

**Track 2 — custom tools, opt-in.** A tool with its own `render`/`on_key` state
machine gains CLI support by declaring two optional attributes (same precedent as
`help_text`/`help_painter` — accessed via `getattr`, not part of the required
`FlintTool` protocol):

```python
cli_params: list[ParamDef] = [...]

def cli_run(self, ctx, args: dict, emit, should_stop) -> None:
    ...
    emit({"type": "line", "text": "..."})   # or {"type": "result", "data": {...}}
```

Tools without `cli_run` are simply absent from `GET /api/cli/tools` — no error, no
placeholder entry. Track 2 has no shared "busy" field across 49 different hand-rolled
tools, so `CliDispatcher` guards CLI-vs-CLI concurrency for these with its own
`dict[str, Thread]`; it does not guard against a simultaneous on-device run of the
same Track 2 tool.

### Protocol

- `GET /api/cli/tools` → `[{"id": ..., "params": [ParamDef as JSON, ...]}, ...]`
- `WS /ws/cli/<tool_id>` — client sends `{"args": {...}}` to start; server streams
  NDJSON events until a terminal one:
  - `{"type": "line", "text": ...}`
  - `{"type": "result", "data": {...}}`
  - `{"type": "exit", "code": int}`
  - `{"type": "error", "error": "not_cli_capable" | "tool_busy" | "invalid_params", "field"?: str}`
  - Client may send `{"type": "stop"}` at any time; a disconnect is treated the same
    way (prevents an orphaned scan/attack surviving a dropped SSH session).

## Adding CLI support to a Track 2 tool

1. Add `cli_params: list[ParamDef]` describing the flags (same `ParamDef` shape
   used by `ParamScreen` — `key`, `label`, `type`, `default`, `required`, `choices`,
   ...).
2. Add `cli_run(self, ctx, args, emit, should_stop)`. Poll `should_stop()` in any
   loop the way `ShellTool` polls `self._killed`; call `emit(...)` for output
   instead of updating `render()` state.
3. No changes to `render()`/`on_key()` — Track 2 CLI support is fully additive.

## Non-goals (as of the initial implementation)

- `--detach` / jobs surviving an SSH disconnect.
- Day-one CLI parity for every Track 2 tool — added incrementally on demand.
- Enforcing `min`/`max` bounds server-side — `validate_params()` currently checks
  only `required` and `choices`/`enum`.

## Testing

Server-side (`flint/web/cli_api.py`, `CliDispatcher`, `build_argv`,
`validate_params`) is tested with `FLINT_MOCK_HAL=1`, no hardware needed — see
`tests/test_cli_api.py`, `tests/test_web_cli_routes.py`,
`tests/pixie/test_param_screen_build_argv.py`,
`tests/pixie/test_param_validation.py`. The client is tested against a fake
HTTP/WS server (`tests/test_cli_client.py`, `tests/test_cli_main.py`,
`tests/test_cli_format.py`), isolated from the real `flint/web` stack.

Unit tests build `FlintWebServer` without `auth=`, which bypasses the real
two-port auth split (`/api/auth/*` lives on a separate ephemeral port from the
main server — see Auth above). For changes touching auth, login, or the
process/network boundary, validate against a real process pair instead of only
in-process tests:

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  FLINT_HEADLESS=1 FLINT_WEB=1 FLINT_WEB_PORT=18099 .venv/bin/python -m flint.main &

flint-cli --port 18099 tools
```
