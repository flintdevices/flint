# Design: PayloadGenTool — Post-Generate Flow

**Date:** 2026-06-22
**Status:** Approved
**Issue:** [#198 — Refactor: extract reusable HTTP file server and TCP listener helpers](https://github.com/flintdevices/flint/issues/198)

## Summary

Extend `PayloadGenTool` with a sequential guided flow after payload generation: serve the generated file over HTTP, then catch the reverse/bind shell. Everything runs pure-Python, on-device, no Metasploit dependency.

## State Machine

Current: `PARAMS → RESULT`

Extended:

```
PARAMS
  └─[OK]→ RESULT (generation thread)
             ├─[ERROR] BACK → PARAMS
             └─[DONE] OK → SERVE_CONFIRM
                              ├─[BACK] → PARAMS
                              └─[OK] → SERVE (HTTP server thread starts)
                                         ├─[OK] → LISTEN_CONFIRM (server keeps running)
                                         └─[BACK] → stop server, PARAMS
                                                    LISTEN_CONFIRM
                                                      ├─[BACK] → stop server, PARAMS
                                                      └─[OK] → LISTEN (socket thread starts)
                                                                  └─[BACK] → stop socket, stop server, PARAMS
```

Key assignment follows ADR-0012 priority order throughout:
- `OK` = primary action (advance / confirm)
- `BACK` = cancel / exit (always reserved)

## Components

### `_HttpFileServer` (private class, inside `payload_gen.py`)

Serves a single file over HTTP on a configurable port.

- Backed by `threading.Thread` + `http.server.HTTPServer` with a custom `BaseHTTPRequestHandler`
- Responds to any GET path with the configured file's bytes and `Content-Type: application/octet-stream`
- Interface:
  - `start(path: str, port: int) → None` — raises `OSError` if port is occupied
  - `stop() → None` — idempotent
  - `port: int`, `url: str` (read-only properties after start)
- Local IP detected via UDP connect trick (`socket` to `8.8.8.8:80`, no packet sent)

### `_TcpListener` (private class, inside `payload_gen.py`)

Catches a reverse shell (listen mode) or connects to a bind shell (connect mode).

- `mode = "listen"` → `bind + listen + accept` (blocks in thread until connection or stop)
- `mode = "connect"` → `socket.connect` to target host:port
- Mode derived automatically from payload name: `"reverse"` in name → `"listen"`, else `"connect"`
- Received bytes appended to a `collections.deque` (max 200 lines, thread-safe via `threading.Lock`)
- Interface:
  - `start(host: str, port: int, mode: str) → None`
  - `stop() → None` — idempotent, closes socket
  - `lines: list[str]` — snapshot of buffer for rendering
  - `peer: str | None` — `"<ip>:<port>"` once connected, `None` while waiting

### State on `PayloadGenTool`

No new classes beyond the two above. Added instance attributes:

```python
self._http_server: _HttpFileServer | None = None
self._listener: _TcpListener | None = None
self._serve_port: int = 9191
self._serve_file: str = ""       # populated from outfile after generation
self._listen_port: int = 4444    # populated from lport after generation
self._listen_mode: str = "listen"
```

Both are stopped and set to `None` in `deinit()`.

## Screens

All new states use the existing `Canvas` + `draw_tool_header` + `render_key_hints` pattern.

### SERVE_CONFIRM

- Two editable fields via `TextInput` + `FocusRing`:
  - `Port` (int, default `9191` — chosen to avoid conflict with web server `:8080`, codegotchi, etc.)
  - `File` (string, pre-filled with the generated `outfile`)
- Key hints: `OK=Serve  BACK=Back`

### SERVE

- Status text: `"Serving :<port>"` + full URL `http://<local_ip>:<port>/<filename>`
- Server continues running when user presses OK to advance
- Key hints: `OK=Next  BACK=Stop`

### LISTEN_CONFIRM

- Two fields:
  - `Port` (int, pre-filled with payload's LPORT — editable)
  - `Mode` (read-only label: `LISTEN` for reverse payloads, `CONNECT` for bind payloads)
- Key hints: `OK=Listen  BACK=Back`

### LISTEN

- Status line: `"Waiting..."` → `"Connected: <ip>:<port>"` once socket is established
- Output area: last N lines from `_TcpListener.lines` that fit the available height (font_size_xs, no scroll)
- Output is read-only (no stdin forwarding — see future work below)
- Key hints: `BACK=Stop`

## Cleanup / deinit contract

`deinit()` must:
1. Stop `_listener` if running
2. Stop `_http_server` if running
3. Join both threads with `timeout=2`
4. Set both to `None`
5. Reset `_state = "PARAMS"`

This is idempotent — safe to call even if init partially failed.

## Error handling

| Situation | Behavior |
|---|---|
| Port occupied on SERVE_CONFIRM OK | Show error inline, stay in SERVE_CONFIRM |
| File not found on SERVE_CONFIRM OK | Show error inline, stay in SERVE_CONFIRM |
| Socket error on LISTEN_CONFIRM OK | Show error in LISTEN state, BACK to PARAMS |
| HTTP server dies mid-session | SERVE state shows error label, BACK cleans up |

## Future work

- **Interactive shell terminal** (stdin forwarding): out of scope for this iteration. The bidirectional widget needed (mini terminal with input inline) is a separate feature.
- **Extract shared helpers** ([#198](https://github.com/flintdevices/flint/issues/198)): once a second tool needs `_HttpFileServer` or `_TcpListener`, extract to `tools/net/_serve.py` and `tools/net/_listen.py`.

## What is NOT changing

- `tools/net/shell_tools/nc.py` — untouched
- `tools/net/_shellcode.py` — untouched
- The existing `PARAMS → RESULT` flow — additive change only, no regressions
- The `@flint_tool` contract, `init`/`deinit` signatures, `render` signature
