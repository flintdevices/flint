# PayloadGenTool Post-Generate Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend `PayloadGenTool` with a sequential post-generation flow: serve the generated file over HTTP, then catch the reverse/bind shell — all pure-Python, no Metasploit, no external tools.

**Architecture:** Two private helper classes (`_HttpFileServer`, `_TcpListener`) embedded directly in `tools/net/payload_gen.py`. The tool's state machine grows from 2 states (`PARAMS`, `RESULT`) to 6 (`PARAMS`, `RESULT`, `SERVE_CONFIRM`, `SERVE`, `LISTEN_CONFIRM`, `LISTEN`). Each new state has a corresponding render branch and `on_key` branch, following the existing Canvas/ParamScreen pattern.

**Tech Stack:** Python stdlib only — `http.server`, `socketserver`, `socket`, `collections.deque`, `threading`. No new dependencies.

---

## File Map

| File | Change |
|------|--------|
| `tools/net/payload_gen.py` | Add `_HttpFileServer`, `_TcpListener`, 4 new states, render/on_key branches |
| `tests/test_payload_gen_tool.py` | Add tests for new helpers and state transitions |

---

## Task 1: `_HttpFileServer` — pure-Python HTTP file server

**Files:**
- Modify: `tools/net/payload_gen.py` — add `_HttpFileServer` class before `_PAYLOAD_NAMES`
- Test: `tests/test_payload_gen_tool.py` — add HTTP server tests

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_payload_gen_tool.py` after the existing imports:

```python
import urllib.request
import threading as _threading
```

Add after the last test in the file:

```python
# --- _HttpFileServer ---

def test_http_server_serves_file():
    from tools.net.payload_gen import _HttpFileServer
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"\xde\xad\xbe\xef" * 4)
        path = f.name
    try:
        srv = _HttpFileServer()
        srv.start(path, port=19191)
        try:
            data = urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/payload.bin", timeout=3).read()
            assert data == b"\xde\xad\xbe\xef" * 4
        finally:
            srv.stop()
    finally:
        Path(path).unlink(missing_ok=True)


def test_http_server_stop_is_idempotent():
    from tools.net.payload_gen import _HttpFileServer
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"x")
        path = f.name
    try:
        srv = _HttpFileServer()
        srv.start(path, port=19192)
        srv.stop()
        srv.stop()  # must not raise
    finally:
        Path(path).unlink(missing_ok=True)


def test_http_server_port_occupied_raises():
    from tools.net.payload_gen import _HttpFileServer
    import socket as _socket
    blocker = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    blocker.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
    blocker.bind(("127.0.0.1", 19193))
    blocker.listen(1)
    try:
        srv = _HttpFileServer()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
            f.write(b"x")
            path = f.name
        try:
            with pytest.raises(OSError):
                srv.start(path, port=19193)
        finally:
            Path(path).unlink(missing_ok=True)
    finally:
        blocker.close()


def test_http_server_url_property():
    from tools.net.payload_gen import _HttpFileServer
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"x")
        path = f.name
    try:
        srv = _HttpFileServer()
        srv.start(path, port=19194)
        try:
            assert srv.url.startswith("http://")
            assert ":19194/" in srv.url
        finally:
            srv.stop()
    finally:
        Path(path).unlink(missing_ok=True)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_http_server_serves_file -v
```

Expected: `ImportError: cannot import name '_HttpFileServer' from 'tools.net.payload_gen'`

- [ ] **Step 3: Implement `_HttpFileServer` in `payload_gen.py`**

Add after the existing imports block (before `_PAYLOAD_NAMES = list(PAYLOADS.keys())`):

```python
import http.server
import socketserver


def _get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class _HttpFileServer:
    """Serves a single file over HTTP. Thread-safe start/stop."""

    def __init__(self) -> None:
        self._server: socketserver.TCPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0
        self._url: str = ""

    @property
    def port(self) -> int:
        return self._port

    @property
    def url(self) -> str:
        return self._url

    def start(self, path: str, port: int) -> None:
        file_bytes = Path(path).read_bytes()
        filename = Path(path).name

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(file_bytes)))
                self.end_headers()
                self.wfile.write(file_bytes)

            def log_message(self, fmt: str, *args: object) -> None:  # silence access log
                pass

        self._server = socketserver.TCPServer(("0.0.0.0", port), _Handler)
        self._server.allow_reuse_address = True
        self._port = port
        ip = _get_local_ip()
        self._url = f"http://{ip}:{port}/{filename}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "http_server" -v
```

Expected: 4 tests PASS

- [ ] **Step 5: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): add _HttpFileServer pure-Python file server"
```

---

## Task 2: `_TcpListener` — socket listener/connector

**Files:**
- Modify: `tools/net/payload_gen.py` — add `_TcpListener` class after `_HttpFileServer`
- Test: `tests/test_payload_gen_tool.py` — add TCP listener tests

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- _TcpListener ---

def test_tcp_listener_listen_mode_accepts_connection():
    from tools.net.payload_gen import _TcpListener
    listener = _TcpListener()
    listener.start(host="127.0.0.1", port=19200, mode="listen")
    time.sleep(0.05)
    try:
        with socket.create_connection(("127.0.0.1", 19200), timeout=2) as conn:
            conn.sendall(b"hello\n")
            time.sleep(0.1)
        lines = listener.lines
        assert any("hello" in l for l in lines)
    finally:
        listener.stop()


def test_tcp_listener_peer_is_set_after_connect():
    from tools.net.payload_gen import _TcpListener
    listener = _TcpListener()
    listener.start(host="127.0.0.1", port=19201, mode="listen")
    time.sleep(0.05)
    try:
        with socket.create_connection(("127.0.0.1", 19201), timeout=2) as conn:
            time.sleep(0.1)
        deadline = time.perf_counter() + 2
        while listener.peer is None and time.perf_counter() < deadline:
            time.sleep(0.05)
        assert listener.peer is not None
    finally:
        listener.stop()


def test_tcp_listener_stop_is_idempotent():
    from tools.net.payload_gen import _TcpListener
    listener = _TcpListener()
    listener.start(host="127.0.0.1", port=19202, mode="listen")
    listener.stop()
    listener.stop()  # must not raise


def test_tcp_listener_connect_mode_receives_data():
    from tools.net.payload_gen import _TcpListener
    # Start a local echo-like server first
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 19203))
    srv.listen(1)
    srv.settimeout(3)

    def _server():
        try:
            conn, _ = srv.accept()
            conn.sendall(b"bind-shell-banner\n")
            conn.close()
        except Exception:
            pass
        finally:
            srv.close()

    t = _threading.Thread(target=_server, daemon=True)
    t.start()
    time.sleep(0.05)

    listener = _TcpListener()
    listener.start(host="127.0.0.1", port=19203, mode="connect")
    t.join(timeout=3)
    time.sleep(0.2)
    try:
        lines = listener.lines
        assert any("bind-shell-banner" in l for l in lines)
    finally:
        listener.stop()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_tcp_listener_listen_mode_accepts_connection -v
```

Expected: `ImportError: cannot import name '_TcpListener' from 'tools.net.payload_gen'`

- [ ] **Step 3: Implement `_TcpListener` in `payload_gen.py`**

Add after `_HttpFileServer` class (before `_PAYLOAD_NAMES`):

```python
class _TcpListener:
    """Catches a reverse shell (listen) or connects to a bind shell (connect).
    Received lines go into a capped deque; read via .lines snapshot."""

    _MAX_LINES = 200

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._buf: collections.deque[str] = collections.deque(maxlen=self._MAX_LINES)
        self._lock = threading.Lock()
        self._peer: str | None = None

    @property
    def lines(self) -> list[str]:
        with self._lock:
            return list(self._buf)

    @property
    def peer(self) -> str | None:
        with self._lock:
            return self._peer

    def start(self, host: str, port: int, mode: str) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, args=(host, port, mode), daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self, host: str, port: int, mode: str) -> None:
        try:
            if mode == "listen":
                self._run_listen(host, port)
            else:
                self._run_connect(host, port)
        except OSError as exc:
            with self._lock:
                self._buf.append(f"[error] {exc}")

    def _run_listen(self, host: str, port: int) -> None:
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.settimeout(1.0)
        server_sock.bind((host, port))
        server_sock.listen(1)
        self._sock = server_sock
        conn = None
        try:
            while not self._stop_event.is_set():
                try:
                    conn, addr = server_sock.accept()
                    break
                except socket.timeout:
                    continue
            if conn is None:
                return
            with self._lock:
                self._peer = f"{addr[0]}:{addr[1]}"
            self._read_socket(conn)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
            try:
                server_sock.close()
            except OSError:
                pass

    def _run_connect(self, host: str, port: int) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5.0)
        sock.connect((host, port))
        sock.settimeout(None)
        self._sock = sock
        with self._lock:
            self._peer = f"{host}:{port}"
        self._read_socket(sock)

    def _read_socket(self, conn: socket.socket) -> None:
        conn.settimeout(0.5)
        buf = b""
        while not self._stop_event.is_set():
            try:
                chunk = conn.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                decoded = line.decode("utf-8", errors="replace").rstrip("\r")
                with self._lock:
                    self._buf.append(decoded)
        if buf:
            with self._lock:
                self._buf.append(buf.decode("utf-8", errors="replace"))
```

Also add `import collections` to the imports block at the top of `payload_gen.py`.

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "tcp_listener" -v
```

Expected: 4 tests PASS

- [ ] **Step 5: Run the full test suite to confirm no regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -v
```

Expected: all pre-existing tests PASS

- [ ] **Step 6: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): add _TcpListener for reverse/bind shell catching"
```

---

## Task 3: State machine expansion — new instance attributes and `init`/`deinit`

**Files:**
- Modify: `tools/net/payload_gen.py` — `__init__`, `init`, `deinit`
- Test: `tests/test_payload_gen_tool.py` — deinit cleanup tests

- [ ] **Step 1: Write failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- new state attributes ---

def test_tool_has_post_gen_attributes(tool, ctx):
    tool.init(ctx)
    assert hasattr(tool, "_http_server")
    assert hasattr(tool, "_listener")
    assert hasattr(tool, "_serve_port")
    assert hasattr(tool, "_serve_file")
    assert hasattr(tool, "_listen_port")
    assert hasattr(tool, "_listen_mode")
    tool.deinit(ctx)


def test_serve_port_default_is_9191(tool, ctx):
    tool.init(ctx)
    assert tool._serve_port == 9191
    tool.deinit(ctx)


def test_deinit_stops_http_server(tool, ctx):
    from tools.net.payload_gen import _HttpFileServer
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"x")
        path = f.name
    try:
        tool._http_server = _HttpFileServer()
        tool._http_server.start(path, port=19210)
        tool.deinit(ctx)
        assert tool._http_server is None
    finally:
        Path(path).unlink(missing_ok=True)


def test_deinit_stops_listener(tool, ctx):
    from tools.net.payload_gen import _TcpListener
    tool.init(ctx)
    tool._listener = _TcpListener()
    tool._listener.start(host="127.0.0.1", port=19211, mode="listen")
    tool.deinit(ctx)
    assert tool._listener is None
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_tool_has_post_gen_attributes -v
```

Expected: FAIL — attributes don't exist yet

- [ ] **Step 3: Expand `__init__`, `init`, `deinit` in `PayloadGenTool`**

Replace the existing `__init__` with:

```python
def __init__(self) -> None:
    self._param_screen: ParamScreen | None = None
    self._state: str = "PARAMS"
    self._result_msg: str = ""
    self._error: str | None = None
    self._worker: threading.Thread | None = None
    self._lock = threading.Lock()
    self._http_server: _HttpFileServer | None = None
    self._listener: _TcpListener | None = None
    self._serve_port: int = 9191
    self._serve_file: str = ""
    self._listen_port: int = 4444
    self._listen_mode: str = "listen"
```

Replace the existing `deinit` with:

```python
def deinit(self, ctx: "FlintContext") -> None:
    if self._worker is not None:
        self._worker.join(timeout=2)
        self._worker = None
    if self._listener is not None:
        self._listener.stop()
        self._listener = None
    if self._http_server is not None:
        self._http_server.stop()
        self._http_server = None
    self._param_screen = None
    self._state = "PARAMS"
    self._error = None
    self._serve_file = ""
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "post_gen or serve_port or deinit" -v
```

Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): expand state machine attrs and deinit cleanup"
```

---

## Task 4: `_generate` populates post-gen fields; RESULT → SERVE_CONFIRM transition

**Files:**
- Modify: `tools/net/payload_gen.py` — `_generate`, `on_key`
- Test: `tests/test_payload_gen_tool.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- generate populates serve/listen fields ---

def test_generate_populates_serve_file(tool, ctx):
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        outpath = f.name
    try:
        tool._param_screen.values["payload"] = "linux/x64/shell_reverse_tcp"
        tool._param_screen.values["lhost"] = "127.0.0.1"
        tool._param_screen.values["lport"] = 4444
        tool._param_screen.values["format"] = "raw"
        tool._param_screen.values["outfile"] = outpath
        tool._generate()
        assert tool._serve_file == outpath
    finally:
        Path(outpath).unlink(missing_ok=True)
        tool.deinit(ctx)


def test_generate_populates_listen_port(tool, ctx):
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        outpath = f.name
    try:
        tool._param_screen.values["payload"] = "linux/x64/shell_reverse_tcp"
        tool._param_screen.values["lhost"] = "127.0.0.1"
        tool._param_screen.values["lport"] = 1234
        tool._param_screen.values["format"] = "raw"
        tool._param_screen.values["outfile"] = outpath
        tool._generate()
        assert tool._listen_port == 1234
    finally:
        Path(outpath).unlink(missing_ok=True)
        tool.deinit(ctx)


def test_generate_reverse_sets_listen_mode(tool, ctx):
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        outpath = f.name
    try:
        tool._param_screen.values["payload"] = "linux/x64/shell_reverse_tcp"
        tool._param_screen.values["lhost"] = "127.0.0.1"
        tool._param_screen.values["lport"] = 4444
        tool._param_screen.values["format"] = "raw"
        tool._param_screen.values["outfile"] = outpath
        tool._generate()
        assert tool._listen_mode == "listen"
    finally:
        Path(outpath).unlink(missing_ok=True)
        tool.deinit(ctx)


def test_generate_bind_sets_connect_mode(tool, ctx):
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        outpath = f.name
    try:
        tool._param_screen.values["payload"] = "linux/x64/shell_bind_tcp"
        tool._param_screen.values["lhost"] = "0.0.0.0"
        tool._param_screen.values["lport"] = 4444
        tool._param_screen.values["format"] = "raw"
        tool._param_screen.values["outfile"] = outpath
        tool._generate()
        assert tool._listen_mode == "connect"
    finally:
        Path(outpath).unlink(missing_ok=True)
        tool.deinit(ctx)


# --- RESULT → SERVE_CONFIRM transition ---

def test_ok_on_done_result_transitions_to_serve_confirm(tool, ctx):
    tool.init(ctx)
    tool._state = "RESULT"
    tool._result_msg = "/tmp/x (76 bytes, raw)"
    tool._error = None
    tool.on_key(ctx, "OK")
    assert tool._state == "SERVE_CONFIRM"
    tool.deinit(ctx)


def test_ok_on_error_result_does_not_transition(tool, ctx):
    tool.init(ctx)
    tool._state = "RESULT"
    tool._error = "some error"
    tool.on_key(ctx, "OK")
    assert tool._state == "RESULT"
    tool.deinit(ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_generate_populates_serve_file -v
```

Expected: FAIL

- [ ] **Step 3: Update `_generate` and `on_key` in `PayloadGenTool`**

In `_generate`, after the successful `Path(outfile).write_bytes(data)` line and before setting `_result_msg`, add:

```python
            with self._lock:
                self._serve_file = outfile
                self._listen_port = lport
                self._listen_mode = "listen" if "reverse" in payload else "connect"
```

In `on_key`, replace the `elif self._state == "RESULT":` block with:

```python
        elif self._state == "RESULT":
            if key == "BACK":
                return "BACK"
            if key == "OK" and not self._error:
                self._state = "SERVE_CONFIRM"
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "generate_populates or listen_mode or serve_confirm" -v
```

Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): populate serve/listen fields after generate, RESULT→SERVE_CONFIRM"
```

---

## Task 5: SERVE_CONFIRM state — form + on_key + render

**Files:**
- Modify: `tools/net/payload_gen.py` — `__init__`, `init`, `on_key`, `render`
- Test: `tests/test_payload_gen_tool.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- SERVE_CONFIRM ---

def test_back_on_serve_confirm_returns_params(tool, ctx):
    tool.init(ctx)
    tool._state = "SERVE_CONFIRM"
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_ok_on_serve_confirm_starts_server_and_transitions(tool, ctx):
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"payload")
        path = f.name
    try:
        tool._serve_file = path
        tool._serve_port = 19220
        tool._state = "SERVE_CONFIRM"
        # Simulate ParamScreen for SERVE_CONFIRM returning values
        tool._serve_param_screen.values["port"] = 19220
        tool._serve_param_screen.values["file"] = path
        # Drive OK through the param screen until it submits
        tool._serve_param_screen._submitted = True
        tool.on_key(ctx, "OK")
        time.sleep(0.1)
        assert tool._state == "SERVE"
        assert tool._http_server is not None
    finally:
        tool.deinit(ctx)
        Path(path).unlink(missing_ok=True)


def test_render_serve_confirm_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._state = "SERVE_CONFIRM"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_back_on_serve_confirm_returns_params -v
```

Expected: FAIL — state not handled

- [ ] **Step 3: Add `_serve_param_screen` and SERVE_CONFIRM handling**

In `__init__`, add after `self._listen_mode`:

```python
    self._serve_param_screen: ParamScreen | None = None
```

In `init`, after `self._param_screen = ParamScreen(...)` block, add:

```python
        self._serve_param_screen = ParamScreen(
            "Serve File",
            [
                ParamDef(key="port", label="Port", type="int", default=9191, min=1, max=65535),
                ParamDef(key="file", label="File", type="string", default="/tmp/payload.bin", required=True),
            ],
            has_keyboard=has_keyboard,
        )
```

In `is_text_editing`, add after the existing check:

```python
        if self._state == "SERVE_CONFIRM" and self._serve_param_screen is not None:
            return self._serve_param_screen.is_text_editing()
```

In `on_key`, add after the `elif self._state == "RESULT":` block:

```python
        elif self._state == "SERVE_CONFIRM":
            if self._serve_param_screen is None:
                return None
            result = self._serve_param_screen.on_key(key)
            if isinstance(result, tuple):
                return result
            if result == "RUN":
                port = int(self._serve_param_screen.values.get("port", 9191))
                file_path = str(self._serve_param_screen.values.get("file", "")).strip()
                self._serve_port = port
                self._serve_file = file_path
                try:
                    self._http_server = _HttpFileServer()
                    self._http_server.start(file_path, port=port)
                    self._state = "SERVE"
                except Exception as exc:
                    self._error = str(exc)
                    self._state = "SERVE_CONFIRM"
            elif result == "BACK":
                return "BACK"
```

In `render`, add a new branch before the existing `if self._state == "PARAMS"` check. Insert at the top of the render method:

```python
        if self._state == "SERVE_CONFIRM" and self._serve_param_screen is not None:
            self._serve_param_screen.render(draw, img, theme)
            return
```

Also update `_serve_param_screen` defaults when entering SERVE_CONFIRM state. In the `on_key` RESULT block where state transitions to SERVE_CONFIRM, add:

```python
            if key == "OK" and not self._error:
                self._state = "SERVE_CONFIRM"
                if self._serve_param_screen is not None:
                    self._serve_param_screen.values["port"] = self._serve_port
                    self._serve_param_screen.values["file"] = self._serve_file
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "serve_confirm" -v
```

Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): add SERVE_CONFIRM state with HTTP server startup"
```

---

## Task 6: SERVE state — informational screen + on_key + render

**Files:**
- Modify: `tools/net/payload_gen.py` — `on_key`, `render`
- Test: `tests/test_payload_gen_tool.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- SERVE ---

def test_render_serve_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._state = "SERVE"
    tool._http_server = None  # server may not be running in test
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_ok_on_serve_transitions_to_listen_confirm(tool, ctx):
    tool.init(ctx)
    tool._state = "SERVE"
    tool.on_key(ctx, "OK")
    assert tool._state == "LISTEN_CONFIRM"
    tool.deinit(ctx)


def test_back_on_serve_stops_server_and_exits(tool, ctx):
    from tools.net.payload_gen import _HttpFileServer
    tool.init(ctx)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"x")
        path = f.name
    try:
        tool._http_server = _HttpFileServer()
        tool._http_server.start(path, port=19230)
        tool._state = "SERVE"
        result = tool.on_key(ctx, "BACK")
        assert result == "BACK"
        assert tool._http_server is None
    finally:
        Path(path).unlink(missing_ok=True)
        tool.deinit(ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_ok_on_serve_transitions_to_listen_confirm -v
```

Expected: FAIL

- [ ] **Step 3: Add SERVE handling to `on_key` and `render`**

In `on_key`, add after the `elif self._state == "SERVE_CONFIRM":` block:

```python
        elif self._state == "SERVE":
            if key == "OK":
                self._state = "LISTEN_CONFIRM"
            elif key == "BACK":
                if self._http_server is not None:
                    self._http_server.stop()
                    self._http_server = None
                return "BACK"
```

In `render`, inside the `def _paint` function (the Canvas painter in the existing RESULT render branch), the SERVE render needs its own Canvas branch. Add before the existing Canvas creation that handles RESULT/ERROR. Replace the final `canvas = Canvas(painter=_paint)` block with a new structure that handles all non-PARAMS states. Specifically, add a new `_paint` that branches on `self._state`:

Replace the block from `t = theme if theme is not None else Theme()` to the end of `render` with:

```python
        t = theme if theme is not None else Theme()

        def _paint(c: RenderTarget, canvas_img, rect: tuple[int, int, int, int]) -> None:  # type: ignore[type-arg]
            x0, y0, w, h = rect
            font = load_font(t.font_size_sm)
            font_xs = load_font(t.font_size_xs)

            c.rectangle([(x0, y0), (x0 + w, y0 + h)], fill=t.bg)
            draw_tool_header(c, canvas_img, "Payload Gen", title_color=t.fg, bg_color=t.status_bg)  # type: ignore[arg-type]

            y = y0 + HEADER_H + 10

            if self._state == "RESULT":
                color = ERROR if self._error else SUCCESS
                label = "ERROR" if self._error else "DONE"
                msg = self._error or self._result_msg
                c.text((x0 + 8, y), label, fill=color, font=font)
                y += t.font_size_sm + 6
                max_chars = max(1, (w - 16) // max(1, t.font_size_sm // 2))
                line = ""
                for word in msg.split():
                    if len(line) + len(word) + 1 > max_chars:
                        if line:
                            c.text((x0 + 8, y), line, fill=t.fg, font=font)
                            y += t.font_size_sm + 2
                        line = word
                    else:
                        line = (line + " " + word).strip()
                if line:
                    c.text((x0 + 8, y), line, fill=t.fg, font=font)
                note = "Basic shellcode only — not a msfvenom replacement."
                note_y = y0 + h - HINT_H - t.font_size_xs - 4
                c.text((x0 + 8, note_y), note, fill=t.muted, font=font_xs)

            elif self._state == "SERVE":
                c.text((x0 + 8, y), "SERVING", fill=SUCCESS, font=font)
                y += t.font_size_sm + 6
                url = self._http_server.url if self._http_server else f":{self._serve_port}"
                max_chars = max(1, (w - 16) // max(1, t.font_size_xs // 2))
                for i in range(0, len(url), max_chars):
                    c.text((x0 + 8, y), url[i:i + max_chars], fill=t.fg, font=font_xs)
                    y += t.font_size_xs + 2

            elif self._state == "LISTEN_CONFIRM":
                c.text((x0 + 8, y), "LISTENER", fill=t.fg, font=font)
                y += t.font_size_sm + 8
                port_label = f"Port: {self._listen_port}"
                mode_label = f"Mode: {'LISTEN' if self._listen_mode == 'listen' else 'CONNECT'}"
                c.text((x0 + 8, y), port_label, fill=t.fg, font=font_xs)
                y += t.font_size_xs + 4
                c.text((x0 + 8, y), mode_label, fill=t.muted, font=font_xs)

            elif self._state == "LISTEN":
                status = f"Connected: {self._listener.peer}" if (self._listener and self._listener.peer) else "Waiting..."
                status_color = SUCCESS if (self._listener and self._listener.peer) else WARNING
                c.text((x0 + 8, y), status, fill=status_color, font=font)
                y += t.font_size_sm + 6
                lines = self._listener.lines if self._listener else []
                line_h = t.font_size_xs + 2
                max_lines = max(1, (h - (y - y0) - HINT_H - 4) // line_h)
                for ln in lines[-max_lines:]:
                    c.text((x0 + 8, y), ln[:max_chars] if (max_chars := max(1, (w - 16) // max(1, t.font_size_xs // 2))) else ln, fill=t.fg, font=font_xs)
                    y += line_h

        canvas = Canvas(painter=_paint)
        canvas.render(draw, img, (0, 0, img.width, img.height))  # type: ignore[arg-type]

        hints: list[tuple[str, str]]
        if self._state == "RESULT":
            if self._error:
                hints = [("BACK", "Back")]
            else:
                hints = [("OK", "Next"), ("BACK", "Back")]
        elif self._state == "SERVE":
            hints = [("OK", "Next"), ("BACK", "Stop")]
        elif self._state == "LISTEN_CONFIRM":
            hints = [("OK", "Listen"), ("BACK", "Back")]
        elif self._state == "LISTEN":
            hints = [("BACK", "Stop")]
        else:
            hints = [("BACK", "Back")]
        render_key_hints(draw, img, hints, text_color=t.muted)  # type: ignore[arg-type]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "serve" -v
```

Expected: all PASS

- [ ] **Step 5: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): add SERVE state render and transitions"
```

---

## Task 7: LISTEN_CONFIRM and LISTEN states — on_key + render

**Files:**
- Modify: `tools/net/payload_gen.py` — `on_key` (LISTEN_CONFIRM and LISTEN branches)
- Test: `tests/test_payload_gen_tool.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- LISTEN_CONFIRM ---

def test_back_on_listen_confirm_exits(tool, ctx):
    tool.init(ctx)
    tool._state = "LISTEN_CONFIRM"
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_ok_on_listen_confirm_starts_listener_and_transitions(tool, ctx):
    tool.init(ctx)
    tool._state = "LISTEN_CONFIRM"
    tool._listen_port = 19240
    tool._listen_mode = "listen"
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    assert tool._state == "LISTEN"
    assert tool._listener is not None
    tool.deinit(ctx)


def test_render_listen_confirm_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._state = "LISTEN_CONFIRM"
    tool._listen_port = 4444
    tool._listen_mode = "listen"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# --- LISTEN ---

def test_back_on_listen_stops_listener_and_exits(tool, ctx):
    from tools.net.payload_gen import _TcpListener
    tool.init(ctx)
    tool._listener = _TcpListener()
    tool._listener.start(host="127.0.0.1", port=19241, mode="listen")
    tool._state = "LISTEN"
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    assert tool._listener is None
    tool.deinit(ctx)


def test_render_listen_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._state = "LISTEN"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_listen_state_with_connected_peer_does_not_raise(tool, ctx):
    from tools.net.payload_gen import _TcpListener
    tool.init(ctx)
    tool._state = "LISTEN"
    # Simulate a connected listener with buffered output
    listener = _TcpListener()
    listener._peer = "10.0.0.1:4444"
    listener._buf.extend(["uid=0(root)", "id"])
    tool._listener = listener
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_back_on_listen_confirm_exits -v
```

Expected: FAIL

- [ ] **Step 3: Add LISTEN_CONFIRM and LISTEN branches to `on_key`**

In `on_key`, add after the `elif self._state == "SERVE":` block:

```python
        elif self._state == "LISTEN_CONFIRM":
            if key == "BACK":
                return "BACK"
            if key == "OK":
                try:
                    self._listener = _TcpListener()
                    self._listener.start(
                        host="0.0.0.0" if self._listen_mode == "listen" else "",
                        port=self._listen_port,
                        mode=self._listen_mode,
                    )
                    self._state = "LISTEN"
                except Exception as exc:
                    self._error = str(exc)
        elif self._state == "LISTEN":
            if key == "BACK":
                if self._listener is not None:
                    self._listener.stop()
                    self._listener = None
                if self._http_server is not None:
                    self._http_server.stop()
                    self._http_server = None
                return "BACK"
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "listen" -v
```

Expected: all PASS

- [ ] **Step 5: Run full suite and lint**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -v
make lint
```

Expected: all tests PASS, lint clean

- [ ] **Step 6: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): add LISTEN_CONFIRM and LISTEN states"
```

---

## Task 8: LISTEN_CONFIRM — port editing via TextInput + FocusRing

The LISTEN_CONFIRM screen needs an editable Port field (pre-filled with LPORT). The Mode label is read-only. Replace the static render branch with a mini-form using `TextInput` + `FocusRing`.

**Files:**
- Modify: `tools/net/payload_gen.py` — `__init__`, `init`, `on_key` (LISTEN_CONFIRM), `render` (LISTEN_CONFIRM branch)
- Test: `tests/test_payload_gen_tool.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_payload_gen_tool.py`:

```python
# --- LISTEN_CONFIRM port editing ---

def test_listen_confirm_uses_updated_port(tool, ctx):
    tool.init(ctx)
    tool._state = "LISTEN_CONFIRM"
    tool._listen_port = 4444
    tool._listen_mode = "listen"
    # Simulate user changing port to 5555
    tool._listen_port_input.value = "5555"
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    assert tool._listener is not None
    # listener was started — check the port it bound
    import socket as _socket
    # try to bind the same port — should fail (already bound)
    test_sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    test_sock.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
    try:
        test_sock.bind(("0.0.0.0", 5555))
        test_sock.listen(1)
        # If we get here, port was NOT taken — listener didn't use 5555
        bound_ok = True
    except OSError:
        bound_ok = False
    finally:
        test_sock.close()
    tool.deinit(ctx)
    assert not bound_ok, "Listener should have bound 5555"
```

- [ ] **Step 2: Run to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_listen_confirm_uses_updated_port -v
```

Expected: FAIL — `_listen_port_input` doesn't exist

- [ ] **Step 3: Add `_listen_port_input` and update LISTEN_CONFIRM handling**

In `__init__`, add after `self._serve_param_screen`:

```python
    self._listen_port_input: "TextInput | None" = None
    self._listen_focus = FocusRing(1)
```

Add imports at top of file:

```python
from pixie.widgets.text_input import TextInput
from flint.ui.focus import FocusRing
```

In `init`, after the `_serve_param_screen` initialization, add:

```python
        self._listen_port_input = TextInput(label="Port", value=str(self._listen_port), context="Listener")
        self._listen_focus = FocusRing(1)
```

In `is_text_editing`, add:

```python
        if self._state == "LISTEN_CONFIRM" and self._listen_port_input is not None:
            return self._listen_port_input.is_editing()
```

Replace the LISTEN_CONFIRM branch in `on_key` with:

```python
        elif self._state == "LISTEN_CONFIRM":
            if key == "BACK":
                return "BACK"
            if self._listen_port_input is not None:
                r = self._listen_port_input.on_key(key, has_keyboard=getattr(ctx.capabilities, "has_keyboard", True))
                if isinstance(r, tuple):
                    return r
            if key == "OK":
                try:
                    port = int(self._listen_port_input.value) if self._listen_port_input else self._listen_port
                    self._listen_port = port
                    self._listener = _TcpListener()
                    self._listener.start(
                        host="0.0.0.0" if self._listen_mode == "listen" else "",
                        port=port,
                        mode=self._listen_mode,
                    )
                    self._state = "LISTEN"
                except Exception as exc:
                    self._error = str(exc)
```

Update the LISTEN_CONFIRM branch in `_paint` inside `render`:

```python
            elif self._state == "LISTEN_CONFIRM":
                c.text((x0 + 8, y), "LISTENER", fill=t.fg, font=font)
                y += t.font_size_sm + 8
                if self._listen_port_input is not None:
                    self._listen_port_input.render(
                        c, canvas_img,
                        rect=(x0 + 8, y, w - 16, 14),
                        focused=True,
                        has_keyboard=True,
                    )
                    y += 20
                mode_label = f"Mode: {'LISTEN' if self._listen_mode == 'listen' else 'CONNECT'}"
                c.text((x0 + 8, y), mode_label, fill=t.muted, font=font_xs)
```

Also update when entering LISTEN_CONFIRM from RESULT OK (prepopulate port input):

```python
            if key == "OK" and not self._error:
                self._state = "SERVE_CONFIRM"
                if self._serve_param_screen is not None:
                    self._serve_param_screen.values["port"] = self._serve_port
                    self._serve_param_screen.values["file"] = self._serve_file
                if self._listen_port_input is not None:
                    self._listen_port_input.value = str(self._listen_port)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -k "listen" -v
```

Expected: all PASS

- [ ] **Step 5: Run full suite and lint**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py -v
make lint
```

Expected: all PASS, lint clean

- [ ] **Step 6: Commit**

```bash
git add tools/net/payload_gen.py tests/test_payload_gen_tool.py
git commit -m "feat(payload-gen): editable port in LISTEN_CONFIRM via TextInput"
```

---

## Task 9: Final integration — run all tests, lint, verify render pipeline

**Files:**
- No new files

- [ ] **Step 1: Run the full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: all tests PASS (including pre-existing tests for other tools)

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: no ruff errors, no mypy errors

- [ ] **Step 3: Smoke-test all render states**

Add a final integration render test to `tests/test_payload_gen_tool.py`:

```python
# --- render smoke test for all states ---

@pytest.mark.parametrize("state,setup", [
    ("PARAMS", lambda t: None),
    ("RESULT", lambda t: setattr(t, "_result_msg", "/tmp/x (76 bytes, raw)") or setattr(t, "_error", None)),
    ("RESULT_ERR", lambda t: setattr(t, "_error", "something broke") or setattr(t, "_state", "RESULT")),
    ("SERVE_CONFIRM", lambda t: setattr(t, "_state", "SERVE_CONFIRM")),
    ("SERVE", lambda t: setattr(t, "_state", "SERVE")),
    ("LISTEN_CONFIRM", lambda t: (setattr(t, "_state", "LISTEN_CONFIRM"), setattr(t, "_listen_port", 4444), setattr(t, "_listen_mode", "listen"))),
    ("LISTEN", lambda t: setattr(t, "_state", "LISTEN")),
])
def test_render_all_states_do_not_raise(tool, ctx, state, setup):
    tool.init(ctx)
    if state != "RESULT_ERR":
        tool._state = state
    setup(tool)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
```

Run:

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_payload_gen_tool.py::test_render_all_states_do_not_raise -v
```

Expected: 7 parametrized cases PASS

- [ ] **Step 4: Final commit**

```bash
git add tests/test_payload_gen_tool.py
git commit -m "test(payload-gen): add render smoke test for all 6 states"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Task covering it |
|---|---|
| `_HttpFileServer` with start/stop/port/url | Task 1 |
| `_TcpListener` listen + connect modes, deque buffer, peer property | Task 2 |
| New instance attributes + deinit cleanup | Task 3 |
| `_generate` populates serve/listen fields | Task 4 |
| RESULT → SERVE_CONFIRM on OK (only when no error) | Task 4 |
| SERVE_CONFIRM form (port 9191 default, file pre-filled) | Task 5 |
| SERVE screen (URL display, OK→LISTEN_CONFIRM, BACK stops server) | Task 6 |
| LISTEN_CONFIRM (port editable, mode read-only label) | Tasks 7 + 8 |
| LISTEN (Waiting→Connected status, line buffer output) | Tasks 7 + 6 |
| BACK on LISTEN stops both listener and server | Task 7 |
| deinit stops both helpers idempotently | Task 3 |
| Error handling: port occupied → error inline | Task 5 |
| Key hints per state (ADR-0012 order) | Task 6 |
| `import collections` added | Task 2 |

**Type consistency check:** `_TcpListener.lines` returns `list[str]` (defined Task 2, consumed Task 6). `_HttpFileServer.url` is `str` (defined Task 1, consumed Task 6). `_listen_port_input` is `TextInput | None` (defined Task 8). All consistent.

**Placeholder scan:** No TBD, no TODO, no "similar to task N". All code blocks are complete. ✓
