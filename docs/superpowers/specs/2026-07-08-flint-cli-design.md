# flint-cli — Design

## Purpose

Give command-line access to flint's tools, for use over SSH and for debug sessions
(including Claude Code sessions) where driving the on-device screen/keyboard UI is
impractical. `flint-cli` is a client binary that talks to an already-running `flint`
process — it never instantiates its own HAL, so it never contends for exclusive
hardware (Wi-Fi interface modes, SPI radios, GPIO) with the running instance.

## Non-goals

- Replacing the on-device UI. `flint-cli` is an additional access path, not a
  replacement for `render()`/`on_key()`.
- Running standalone against hardware while no `flint` process is up. If the target
  process isn't running (or its web server is disabled), `flint-cli` fails fast with
  a clear error — it does not fall back to opening the HAL itself.
- Day-one CLI parity for every tool. The mechanism must make full coverage possible,
  but initial implementation covers ShellTool tools automatically and a prioritized
  subset of custom tools (see Coverage).
- Detached/background jobs that survive an SSH disconnect. Out of scope for the MVP
  (see Error handling).

## Architecture

`flint-cli` is a new console script (`flint/cli/`, `flint-cli = "flint.cli.main:main"`
in `pyproject.toml`) that speaks HTTP/WebSocket to the `flint/web/` server already
running inside the target `flint` process (requires `FLINT_WEB=1`). It is a new
consumer of the Web layer, alongside the existing browser UI (screen-cast +
remote-input key injection). Unlike the browser UI, `flint-cli` does not simulate
key presses or read pixels — it talks to tool logic directly through a new headless
RPC surface, bypassing `render()` entirely.

Interaction model: one-shot argv commands, Unix-CLI style. Each invocation is one
tool call with output and an exit code (`flint-cli wifi_scan --iface wlan1 --json`).
Long-running tools (scans, attacks) stream output live to the terminal; Ctrl-C sends
a stop to the remote tool and exits cleanly. No REPL, no session state between
invocations.

Authentication reuses the existing `AuthManager` (`flint/web/auth.py`) used by the
web UI today — same username/password/token setup, same `Bearer <token>` scheme.
`flint-cli login` stores a token locally (e.g. `~/.config/flint/token`); subsequent
commands read it automatically.

```
ssh device
$ flint-cli wifi_scan --iface wlan1 --json
{"bssid": "...", "ssid": "...", "rssi": -42}
{"bssid": "...", "ssid": "...", "rssi": -61}
^C   → sends stop to the remote tool, exits cleanly
```

## Coverage: two tracks

The tool population splits into two groups with very different integration cost:

**Track 1 — ShellTool (34 tools today), automatic, zero per-tool code.** Every
`ShellTool` subclass already declares its parameters via YAML (`tool_yaml`: types,
defaults, choices) and already separates argv construction from execution
(`_build_argv`, per ADR-0011). Today `ParamScreen.build_argv()` reads UI widget
state to build the argv. This gets extracted into a pure function —
`build_argv(param_defs: list[ParamDef], values: dict) -> list[str]` — reusable by
both the UI (`ParamScreen`) and the CLI dispatcher. The server derives the CLI flag
schema straight from the YAML `params` dict; no tool-specific code is needed to gain
CLI support. This is a small, targeted refactor of already-shared logic, not a new
abstraction.

**Track 2 — custom tools (49 today), opt-in, incremental.** Tools with their own
state machine in `render`/`on_key` (`wifi_scan`, `wifi_deauth`, `rf_scan`,
`nfc_scan`, `ble_spam`, etc.) have no such separation. Rather than changing the
`FlintTool` protocol, this follows the existing precedent set by
`help_text`/`help_painter`: **optional attributes, accessed via `getattr()`, not
part of the required Protocol.** A tool may optionally define:

```python
cli_params: list[ParamDef]              # optional, schema for CLI flags
def cli_run(
    self,
    ctx: FlintContext,
    args: dict,
    emit: Callable[[dict], None],        # push {"type": "line"|"result", ...} events
    should_stop: Callable[[], bool],      # polled like ShellTool._killed
) -> None: ...
```

Tools without `cli_run` are reported as not CLI-capable by the discovery endpoint.
Games (`pong`, `snake`, `tetris`) and pure-UI screens (`settings`, `about`, `home`)
are deliberately excluded — they don't make sense headless and get no `cli_run`.
The first batch of Track 2 work targets the security tools most useful over SSH
(Wi-Fi/RF/BLE/NFC scans and attacks); the rest is added on demand, following the
same pattern.

"All tools" is satisfied as an *extensible mechanism*, not a big-bang
implementation.

## Protocol and components

**Server** (`flint/web/cli_api.py`, new module wired into the existing aiohttp/
websockets app in `flint/web/server.py`):

- `GET /api/cli/tools` — lists CLI-capable tools with their schema (`id`, `params`
  as `ParamDef`s), for dynamic discovery and client-side `argparse` generation. No
  tool list is hardcoded in the client.
- `WS /ws/cli/<tool_id>` — execution channel. Client sends `{"args": {...}}` to
  start; server streams NDJSON events:
  - `{"type": "line", "text": ...}` — raw/parsed output line (Track 1, and Track 2
    tools that emit text)
  - `{"type": "result", "data": {...}}` — structured result (Track 2 tools that
    return data, e.g. scan hits)
  - `{"type": "exit", "code": int}` — terminal event
  Client may send `{"type": "stop"}` at any time (Ctrl-C) — internally routed to the
  same cancellation path `BACK` already uses today (`_kill_proc` / `self._killed`),
  reusing existing cancellation logic rather than adding a new one.
- Auth: same `Bearer <token>` extraction already used by the web UI
  (`_extract_token` in `flint/web/server.py`), obtained via `/api/auth/login`.

**Dispatch:** a new `CliDispatcher` resolves `tool_id` via the existing `Registry`
and picks the track: `ShellTool` instances go through the extracted `build_argv` +
`ctx.hal.sys_spawn`/`process_runner` path; otherwise it checks
`getattr(tool, "cli_run", None)` — absent means a structured 404
(`{"error": "not_cli_capable"}`).

**Client** (`flint/cli/`):
- `flint/cli/main.py` — entry point (`flint-cli`), builds `argparse` dynamically
  from `/api/cli/tools`.
- `flint/cli/client.py` — thin HTTP/WS wrapper (host/port/token from `--host`, env
  var, or `~/.config/flint/token`).
- `flint/cli/format.py` — human-readable output by default; `--json` for raw NDJSON
  (scripting, and for Claude Code debug sessions).
- Utility subcommands outside the tool dispatch: `flint-cli login`,
  `flint-cli tools` (list what's available and why some tools are absent).

## Error handling

- Target `flint` process unreachable or web server disabled (`FLINT_WEB=0`) →
  fail fast with a clear message ("flint web server not reachable at host:port —
  start with FLINT_WEB=1"), non-zero exit. No fallback to opening the HAL locally —
  that would reintroduce the hardware contention the chosen transport avoids.
- Tool not CLI-capable → structured server error; client prints "tool '<id>' has no
  CLI support yet" and lists available tools.
- Invalid params (outside `choices`, missing `required`) → validated server-side
  reusing existing `ParamDef` validation (same validation the UI already runs);
  400 with the offending field named.
- Tool already running (e.g. someone started `wifi_deauth` from the on-device UI,
  then also from the CLI) → same single-worker-thread guard tools already have
  (`self._worker`); surfaced as a clear error instead of silent inconsistent state.
- Connection drops mid-stream (SSH session dies) → server detects the WS
  disconnect and treats it as an implicit stop, killing the running job — prevents
  an orphaned scan/attack running unattended. A `--detach` mode for jobs that
  should survive disconnection is a plausible future addition, explicitly out of
  scope for the MVP.

## Testing

- Server-side (`cli_api.py`, `CliDispatcher`, extracted `build_argv`) is tested with
  `FLINT_MOCK_HAL=1`, same as the rest of the suite — no hardware, no new test
  infrastructure.
- Client is tested against a fake HTTP/WS server, isolated from the real `flint/web`
  stack.
- Track 2 tools get `cli_run` tested the same way `on_key` is tested today.
