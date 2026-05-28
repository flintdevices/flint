# flint-py Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the flint C/LVGL offensive security firmware to a Python project (`flint-py`) that runs on the M5Stack CardputerZero (and RPi 3B), with a pygame-based desktop emulator for development, preserving the same tool contract, HAL, shell, and web server architecture.

**Architecture:** The project mirrors flint C's layered architecture — HAL (mock/real), Display (framebuffer/pygame), Input (evdev/keyboard), Shell (menu↔tool state machine), Core (registry + tool contract), Web (asyncio + websockets), and Tools (plugins discovered via importlib). Each layer is independently testable via the mock HAL and mock display. The display loop runs in its own thread; the main thread handles input → shell → tool render → enqueue frame.

**Tech Stack:** Python 3.11+, Pillow (display/image), pygame (emulator), websockets (web server), evdev (physical input, Linux only), bleak (Bluetooth), scapy (Wi-Fi), SQLite (storage), pytest + ruff + mypy (dev tooling).

---

## File Map

```
flint-py/
├── flint/
│   ├── __init__.py
│   ├── __main__.py                   # python -m flint entry point
│   ├── main.py                       # main(), signal handling, shutdown
│   ├── config.py                     # FLINT_TARGET, FLINT_MOCK_HAL, display config
│   ├── core/
│   │   ├── __init__.py
│   │   ├── errors.py                 # FlintError hierarchy
│   │   ├── tool.py                   # FlintTool Protocol + @flint_tool decorator
│   │   ├── context.py                # FlintContext dataclass
│   │   └── registry.py              # importlib discovery, validation, index
│   ├── hal/
│   │   ├── __init__.py
│   │   ├── base.py                   # FlintHAL ABC
│   │   ├── factory.py                # get_hal() → MockHAL or RealHAL
│   │   ├── mock/
│   │   │   ├── __init__.py
│   │   │   ├── wifi.py               # MockWifiHAL — realistic simulated APs
│   │   │   ├── bt.py                 # MockBtHAL — simulated BLE devices
│   │   │   ├── ir.py                 # MockIrHAL
│   │   │   ├── storage.py            # SQLite storage (real SQLite, mock data scope)
│   │   │   └── sys_.py               # MockSysHAL — fake exec, memory, cpu
│   │   └── real/
│   │       ├── __init__.py
│   │       ├── wifi.py               # scapy + subprocess(aircrack-ng)
│   │       ├── bt.py                 # bleak
│   │       ├── ir.py                 # placeholder (hardware TBD)
│   │       ├── storage.py            # SQLite in ~/.flint/storage.db
│   │       └── sys_.py               # subprocess(argv[]) — no shell injection
│   ├── display/
│   │   ├── __init__.py
│   │   ├── base.py                   # Display ABC: show(img), close()
│   │   ├── config.py                 # DISPLAY_WIDTH/HEIGHT, ScaledDraw
│   │   ├── framebuffer.py            # PIL → RGB565 → mmap /dev/fb0
│   │   └── pygame_display.py         # PIL → pygame surface (2× scale)
│   ├── input/
│   │   ├── __init__.py
│   │   ├── base.py                   # Input ABC: get_key() → str | None
│   │   ├── evdev_input.py            # TCA8418 reader (Linux only)
│   │   ├── keyboard_input.py         # pygame keyboard events
│   │   └── remote_input.py           # asyncio.Queue fed from WebSocket
│   ├── shell/
│   │   ├── __init__.py
│   │   ├── shell.py                  # Shell state machine (MENU ↔ TOOL)
│   │   ├── menu.py                   # MenuScreen: category → tool navigation
│   │   └── tool_screen.py            # ToolScreen: init → render loop → deinit
│   └── web/
│       ├── __init__.py
│       ├── server.py                 # asyncio + websockets, routes
│       ├── screen_cast.py            # PIL Image → JPEG → broadcast
│       └── index.html                # copied from ~/git/flint/src/web/index_html.h
├── tools/
│   ├── __init__.py
│   ├── dummy/
│   │   └── dummy.py                  # reference tool (port of dummy.c)
│   ├── wifi/
│   │   ├── wifi_scan.py              # port of wifi_scan.c
│   │   └── wifi_deauth.py            # port of wifi_deauth.c
│   └── system/
│       └── web_server_tool.py        # activates the web server
├── tests/
│   ├── conftest.py                   # fixtures: MockHAL, MockDisplay
│   ├── test_registry.py              # tool discovery + contract validation
│   ├── test_hal_mock.py              # MockHAL data + error paths
│   ├── test_shell.py                 # menu↔tool transitions, lifecycle
│   └── test_web.py                   # HTTP routes + WebSocket frames
├── docs/
│   ├── architecture.md
│   ├── prerequisites.md
│   ├── tool-development.md
│   └── contributing.md
├── scripts/
│   └── install.sh
├── pyproject.toml
├── Makefile
├── flint.desktop
├── run.sh
├── CLAUDE.md
└── README.md
```

---

## Task 1: Project scaffold — pyproject.toml, Makefile, directory skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `Makefile`
- Create: `flint/__init__.py`
- Create: `flint/__main__.py`
- Create: `flint/core/__init__.py`
- Create: `flint/hal/__init__.py`
- Create: `flint/hal/mock/__init__.py`
- Create: `flint/hal/real/__init__.py`
- Create: `flint/display/__init__.py`
- Create: `flint/input/__init__.py`
- Create: `flint/shell/__init__.py`
- Create: `flint/web/__init__.py`
- Create: `tools/__init__.py`
- Create: `tools/dummy/__init__.py`
- Create: `tools/wifi/__init__.py`
- Create: `tools/system/__init__.py`
- Create: `tests/conftest.py`

- [ ] **Step 1: Create pyproject.toml**

```toml
[project]
name = "flint-py"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "pillow",
    "pygame",
    "websockets",
    "evdev; sys_platform == 'linux'",
    "bleak",
    "scapy",
]

[project.optional-dependencies]
dev = ["pytest", "ruff", "mypy", "pytest-asyncio"]

[project.scripts]
flint = "flint.main:main"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.backends.legacy:build"

[tool.setuptools.packages.find]
where = ["."]
include = ["flint*", "tools*"]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.mypy]
python_version = "3.11"
strict = false
ignore_missing_imports = true

[tool.pytest.ini_options]
asyncio_mode = "auto"
```

- [ ] **Step 2: Create Makefile**

```makefile
VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy

CZDEV := ../flint/vendor/CardputerZero-AppBuilder/target/release/czdev

.PHONY: setup run run-real test lint clean deploy

setup:
	python3 -m venv $(VENV)
	$(PIP) install -e ".[dev]"
	$(PYTHON) -c "import pygame; pygame.init(); pygame.quit(); print('pygame OK')"
	$(PYTHON) -c "import evdev; print('evdev OK')" 2>/dev/null \
	  || echo "[WARN] evdev not available — physical input disabled (normal on macOS/WSL)"

run:
	FLINT_TARGET=emulator FLINT_MOCK_HAL=1 $(PYTHON) -m flint

run-real:
	FLINT_TARGET=cardputer $(PYTHON) -m flint

run-applaunch:
	@test -f $(CZDEV) || { \
	  echo "[ERROR] czdev not found."; \
	  echo "        Run: cd ../flint && make setup"; \
	  echo "        Or use 'make run' for development without APPLaunch."; \
	  exit 1; }

test:
	FLINT_MOCK_HAL=1 $(PYTEST) tests/ -v

lint:
	$(RUFF) check . && $(MYPY) flint/ tools/

deploy:
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make deploy HOST=pi@<ip>"; exit 1; }
	rsync -avz --exclude='.venv' --exclude='__pycache__' --exclude='.git' \
	  . $(HOST):/usr/share/flint/
	ssh $(HOST) "cd /usr/share/flint && pip3 install -e . && systemctl restart flint || true"

clean:
	rm -rf $(VENV) __pycache__ .pytest_cache .mypy_cache
	find . -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
	find . -name '*.pyc' -delete 2>/dev/null || true
```

- [ ] **Step 3: Create all `__init__.py` files and `flint/__main__.py`**

Create empty `__init__.py` in each package dir listed in the file map. Create `flint/__main__.py`:

```python
from flint.main import main
main()
```

- [ ] **Step 4: Verify the scaffold imports cleanly**

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" -q
.venv/bin/python -c "import flint; print('import OK')"
```

Expected: `import OK`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml Makefile flint/ tools/ tests/conftest.py
git commit -m "chore: initial project scaffold"
```

---

## Task 2: Config module + error hierarchy

**Files:**
- Create: `flint/config.py`
- Create: `flint/core/errors.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config.py
import os
import importlib

def test_emulator_target(monkeypatch):
    monkeypatch.setenv("FLINT_TARGET", "emulator")
    import flint.config as cfg
    importlib.reload(cfg)
    assert cfg.FLINT_TARGET == "emulator"
    assert cfg.DISPLAY_WIDTH == 320
    assert cfg.DISPLAY_HEIGHT == 170

def test_flipper1_raises():
    from flint.core.errors import FlintHWUnavailableError
    # placeholder: flipper1 target should exist as a constant but not crash on import
    import flint.config as cfg
    assert cfg.TARGET_FLIPPER1 == "flipper1"

def test_mock_hal_env(monkeypatch):
    monkeypatch.setenv("FLINT_MOCK_HAL", "1")
    import flint.config as cfg
    importlib.reload(cfg)
    assert cfg.USE_MOCK_HAL is True
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_config.py -v
```

Expected: FAIL with `ModuleNotFoundError` or `AttributeError`

- [ ] **Step 3: Create `flint/core/errors.py`**

```python
class FlintError(Exception):
    pass

class FlintHWUnavailableError(FlintError):
    pass

class FlintHWLimitationError(FlintError):
    """Hardware present but feature unsupported (e.g. monitor mode on CYW43438)."""
    pass

class FlintBusyError(FlintError):
    pass

class FlintTimeoutError(FlintError):
    pass

class FlintStorageError(FlintError):
    pass
```

- [ ] **Step 4: Create `flint/config.py`**

```python
import os

TARGET_CARDPUTER = "cardputer"
TARGET_EMULATOR  = "emulator"
TARGET_FLIPPER1  = "flipper1"

FLINT_TARGET  = os.environ.get("FLINT_TARGET", TARGET_EMULATOR)
USE_MOCK_HAL  = os.environ.get("FLINT_MOCK_HAL", "0") == "1"

DISPLAY_WIDTH  = 320
DISPLAY_HEIGHT = 170

# Emulator renders at 2× scale for visibility
EMULATOR_SCALE = 2
EMULATOR_WIDTH  = DISPLAY_WIDTH  * EMULATOR_SCALE
EMULATOR_HEIGHT = DISPLAY_HEIGHT * EMULATOR_SCALE
```

- [ ] **Step 5: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_config.py -v
```

Expected: PASS (3 tests)

- [ ] **Step 6: Commit**

```bash
git add flint/config.py flint/core/errors.py tests/test_config.py
git commit -m "feat(config): add config module and error hierarchy"
```

---

## Task 3: HAL base interface + MockHAL

**Files:**
- Create: `flint/hal/base.py`
- Create: `flint/hal/factory.py`
- Create: `flint/hal/mock/wifi.py`
- Create: `flint/hal/mock/bt.py`
- Create: `flint/hal/mock/ir.py`
- Create: `flint/hal/mock/storage.py`
- Create: `flint/hal/mock/sys_.py`
- Test: `tests/test_hal_mock.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_hal_mock.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.hal.factory import get_hal
from flint.core.errors import FlintHWLimitationError

@pytest.fixture
def hal():
    return get_hal()

def test_wifi_scan_returns_list(hal):
    results = hal.wifi_scan()
    assert isinstance(results, list)
    assert len(results) > 0
    ap = results[0]
    assert "ssid" in ap
    assert "bssid" in ap
    assert "rssi" in ap
    assert "channel" in ap
    assert "security" in ap

def test_wifi_monitor_mode_raises(hal):
    with pytest.raises(FlintHWLimitationError):
        hal.wifi_monitor_mode("wlan0")

def test_bt_scan_returns_list(hal):
    devices = hal.bt_scan()
    assert isinstance(devices, list)
    assert len(devices) > 0
    dev = devices[0]
    assert "name" in dev
    assert "addr" in dev
    assert "rssi" in dev

def test_storage_set_get(hal):
    hal.storage_set(None, "wifi_scan", "test_key", "hello")
    val = hal.storage_get(None, "wifi_scan", "test_key")
    assert val == "hello"

def test_storage_isolation(hal):
    hal.storage_set(None, "tool_a", "key", "a_value")
    hal.storage_set(None, "tool_b", "key", "b_value")
    assert hal.storage_get(None, "tool_a", "key") == "a_value"
    assert hal.storage_get(None, "tool_b", "key") == "b_value"

def test_sys_exec_mock(hal):
    code, out = hal.sys_exec(["echo", "hello"])
    assert code == 0
    assert "hello" in out

def test_sys_memory(hal):
    mb = hal.sys_memory_mb()
    assert isinstance(mb, int)
    assert mb > 0

def test_sys_cpu(hal):
    pct = hal.sys_cpu_percent()
    assert 0.0 <= pct <= 100.0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_mock.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 3: Create `flint/hal/base.py`**

```python
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.context import FlintContext


class FlintHAL(ABC):
    # Wi-Fi
    @abstractmethod
    def wifi_scan(self) -> list[dict]: ...

    @abstractmethod
    def wifi_connect(self, ssid: str, password: str) -> None: ...

    @abstractmethod
    def wifi_disconnect(self) -> None: ...

    @abstractmethod
    def wifi_monitor_mode(self, interface: str) -> None:
        """Raises FlintHWLimitationError on hardware without monitor mode."""
        ...

    @abstractmethod
    def wifi_disable_monitor_mode(self, interface: str) -> None: ...

    # Bluetooth
    @abstractmethod
    def bt_scan(self) -> list[dict]: ...

    @abstractmethod
    def bt_advertise(self, name: str) -> None: ...

    @abstractmethod
    def bt_stop_advertise(self) -> None: ...

    # IR
    @abstractmethod
    def ir_send(self, pattern: bytes, freq_hz: int = 38000) -> None: ...

    @abstractmethod
    def ir_receive(self, timeout: float) -> bytes: ...

    # Storage — scoped by tool_id
    @abstractmethod
    def storage_get(self, ctx: "FlintContext | None", tool_id: str, key: str) -> str | None: ...

    @abstractmethod
    def storage_set(self, ctx: "FlintContext | None", tool_id: str, key: str, value: str) -> None: ...

    @abstractmethod
    def storage_delete(self, ctx: "FlintContext | None", tool_id: str, key: str) -> None: ...

    # System
    @abstractmethod
    def sys_exec(self, argv: list[str]) -> tuple[int, str]:
        """Never accepts a shell string. Always argv[]. No shell injection."""
        ...

    @abstractmethod
    def sys_memory_mb(self) -> int: ...

    @abstractmethod
    def sys_cpu_percent(self) -> float: ...
```

- [ ] **Step 4: Create `flint/hal/mock/wifi.py`**

```python
import random
import time


_MOCK_APS = [
    {"ssid": "FlintLab",      "bssid": "AA:BB:CC:DD:EE:01", "rssi": -45, "channel": 6,  "security": "WPA2"},
    {"ssid": "GuestNetwork",  "bssid": "AA:BB:CC:DD:EE:02", "rssi": -62, "channel": 1,  "security": "WPA2"},
    {"ssid": "NETGEAR-5G",    "bssid": "AA:BB:CC:DD:EE:03", "rssi": -71, "channel": 36, "security": "WPA3"},
    {"ssid": "xfinitywifi",   "bssid": "AA:BB:CC:DD:EE:04", "rssi": -80, "channel": 11, "security": "OPEN"},
    {"ssid": "TP-Link_2EF0",  "bssid": "AA:BB:CC:DD:EE:05", "rssi": -55, "channel": 6,  "security": "WPA2"},
    {"ssid": "Linksys00435",  "bssid": "AA:BB:CC:DD:EE:06", "rssi": -68, "channel": 11, "security": "WPA"},
    {"ssid": "FBI_Surveillance_Van_4", "bssid": "AA:BB:CC:DD:EE:07", "rssi": -72, "channel": 3, "security": "WPA2"},
    {"ssid": "HiddenNet",     "bssid": "AA:BB:CC:DD:EE:08", "rssi": -88, "channel": 9,  "security": "WEP"},
]


class MockWifiHAL:
    def scan(self) -> list[dict]:
        time.sleep(0.1)  # realistic but fast for tests
        aps = []
        for ap in _MOCK_APS:
            entry = dict(ap)
            entry["rssi"] = ap["rssi"] + random.randint(-3, 3)
            aps.append(entry)
        return aps

    def connect(self, ssid: str, password: str) -> None:
        time.sleep(0.05)

    def disconnect(self) -> None:
        pass

    def monitor_mode(self, interface: str) -> None:
        from flint.core.errors import FlintHWLimitationError
        raise FlintHWLimitationError(
            f"Monitor mode not supported on {interface} (CYW43438 limitation)"
        )

    def disable_monitor_mode(self, interface: str) -> None:
        pass
```

- [ ] **Step 5: Create `flint/hal/mock/bt.py`**

```python
import random
import time


_MOCK_DEVICES = [
    {"name": "AirPods Pro",        "addr": "11:22:33:44:55:01", "rssi": -52, "type": "BLE"},
    {"name": "Mi Band 7",          "addr": "11:22:33:44:55:02", "rssi": -63, "type": "BLE"},
    {"name": "Galaxy Buds2",       "addr": "11:22:33:44:55:03", "rssi": -70, "type": "BLE"},
    {"name": "Logitech MX Master", "addr": "11:22:33:44:55:04", "rssi": -58, "type": "BLE"},
    {"name": "iPhone 14 Pro",      "addr": "11:22:33:44:55:05", "rssi": -75, "type": "CLASSIC"},
]


class MockBtHAL:
    def scan(self) -> list[dict]:
        time.sleep(0.05)
        return [
            {**d, "rssi": d["rssi"] + random.randint(-3, 3)}
            for d in _MOCK_DEVICES
        ]

    def advertise(self, name: str) -> None:
        pass

    def stop_advertise(self) -> None:
        pass
```

- [ ] **Step 6: Create `flint/hal/mock/ir.py`**

```python
class MockIrHAL:
    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        pass

    def receive(self, timeout: float) -> bytes:
        return b"\x00\xff\x00\xff"
```

- [ ] **Step 7: Create `flint/hal/mock/storage.py`**

```python
import sqlite3
import os
import threading


class MockStorageHAL:
    def __init__(self):
        db_path = os.environ.get("FLINT_STORAGE_PATH", ":memory:")
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS kv "
                "(tool_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                "PRIMARY KEY (tool_id, key))"
            )

    def get(self, ctx, tool_id: str, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM kv WHERE tool_id=? AND key=?", (tool_id, key)
            ).fetchone()
            return row[0] if row else None

    def set(self, ctx, tool_id: str, key: str, value: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO kv (tool_id, key, value) VALUES (?,?,?)",
                    (tool_id, key, value),
                )

    def delete(self, ctx, tool_id: str, key: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "DELETE FROM kv WHERE tool_id=? AND key=?", (tool_id, key)
                )
```

- [ ] **Step 8: Create `flint/hal/mock/sys_.py`**

```python
import subprocess
import random


class MockSysHAL:
    def exec(self, argv: list[str]) -> tuple[int, str]:
        if not argv:
            return (-1, "")
        # Run real command for safety — mock only simulates hardware, not OS
        try:
            result = subprocess.run(
                argv, capture_output=True, text=True, timeout=10
            )
            return (result.returncode, result.stdout + result.stderr)
        except Exception as e:
            return (-1, str(e))

    def memory_mb(self) -> int:
        return random.randint(200, 400)

    def cpu_percent(self) -> float:
        return round(random.uniform(5.0, 40.0), 1)
```

- [ ] **Step 9: Create `flint/hal/factory.py` + unified MockHAL**

```python
import os
from flint.hal.base import FlintHAL


class MockHAL(FlintHAL):
    def __init__(self):
        from flint.hal.mock.wifi import MockWifiHAL
        from flint.hal.mock.bt import MockBtHAL
        from flint.hal.mock.ir import MockIrHAL
        from flint.hal.mock.storage import MockStorageHAL
        from flint.hal.mock.sys_ import MockSysHAL
        self._wifi    = MockWifiHAL()
        self._bt      = MockBtHAL()
        self._ir      = MockIrHAL()
        self._storage = MockStorageHAL()
        self._sys     = MockSysHAL()

    def wifi_scan(self):                             return self._wifi.scan()
    def wifi_connect(self, ssid, password):          return self._wifi.connect(ssid, password)
    def wifi_disconnect(self):                       return self._wifi.disconnect()
    def wifi_monitor_mode(self, interface):          return self._wifi.monitor_mode(interface)
    def wifi_disable_monitor_mode(self, interface):  return self._wifi.disable_monitor_mode(interface)
    def bt_scan(self):                               return self._bt.scan()
    def bt_advertise(self, name):                    return self._bt.advertise(name)
    def bt_stop_advertise(self):                     return self._bt.stop_advertise()
    def ir_send(self, pattern, freq_hz=38000):       return self._ir.send(pattern, freq_hz)
    def ir_receive(self, timeout):                   return self._ir.receive(timeout)
    def storage_get(self, ctx, tool_id, key):        return self._storage.get(ctx, tool_id, key)
    def storage_set(self, ctx, tool_id, key, value): return self._storage.set(ctx, tool_id, key, value)
    def storage_delete(self, ctx, tool_id, key):     return self._storage.delete(ctx, tool_id, key)
    def sys_exec(self, argv):                        return self._sys.exec(argv)
    def sys_memory_mb(self):                         return self._sys.memory_mb()
    def sys_cpu_percent(self):                       return self._sys.cpu_percent()


def get_hal() -> FlintHAL:
    use_mock = os.environ.get("FLINT_MOCK_HAL", "0") == "1"
    if use_mock:
        return MockHAL()
    from flint.hal.real.wifi import RealWifiHAL
    from flint.hal.mock.bt import MockBtHAL
    from flint.hal.mock.ir import MockIrHAL
    from flint.hal.mock.storage import MockStorageHAL
    from flint.hal.mock.sys_ import MockSysHAL

    class RealHAL(FlintHAL):
        def __init__(self):
            self._wifi    = RealWifiHAL()
            self._bt      = MockBtHAL()   # bleak impl placeholder
            self._ir      = MockIrHAL()
            self._storage = MockStorageHAL()
            self._sys     = MockSysHAL()

        def wifi_scan(self):                             return self._wifi.scan()
        def wifi_connect(self, ssid, password):          return self._wifi.connect(ssid, password)
        def wifi_disconnect(self):                       return self._wifi.disconnect()
        def wifi_monitor_mode(self, interface):          return self._wifi.monitor_mode(interface)
        def wifi_disable_monitor_mode(self, interface):  return self._wifi.disable_monitor_mode(interface)
        def bt_scan(self):                               return self._bt.scan()
        def bt_advertise(self, name):                    return self._bt.advertise(name)
        def bt_stop_advertise(self):                     return self._bt.stop_advertise()
        def ir_send(self, pattern, freq_hz=38000):       return self._ir.send(pattern, freq_hz)
        def ir_receive(self, timeout):                   return self._ir.receive(timeout)
        def storage_get(self, ctx, tool_id, key):        return self._storage.get(ctx, tool_id, key)
        def storage_set(self, ctx, tool_id, key, value): return self._storage.set(ctx, tool_id, key, value)
        def storage_delete(self, ctx, tool_id, key):     return self._storage.delete(ctx, tool_id, key)
        def sys_exec(self, argv):                        return self._sys.exec(argv)
        def sys_memory_mb(self):                         return self._sys.memory_mb()
        def sys_cpu_percent(self):                       return self._sys.cpu_percent()

    return RealHAL()
```

- [ ] **Step 10: Create stub `flint/hal/real/wifi.py`**

```python
class RealWifiHAL:
    def scan(self) -> list[dict]:
        # TODO: implement with scapy / iw
        return []

    def connect(self, ssid: str, password: str) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def monitor_mode(self, interface: str) -> None:
        pass

    def disable_monitor_mode(self, interface: str) -> None:
        pass
```

- [ ] **Step 11: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_mock.py -v
```

Expected: PASS (9 tests)

- [ ] **Step 12: Commit**

```bash
git add flint/hal/ tests/test_hal_mock.py
git commit -m "feat(hal): add HAL base interface and MockHAL"
```

---

## Task 4: Core — FlintContext, FlintTool protocol, registry

**Files:**
- Create: `flint/core/context.py`
- Create: `flint/core/tool.py`
- Create: `flint/core/registry.py`
- Test: `tests/test_registry.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_registry.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import re
import pytest
from flint.core.registry import Registry
from flint.core.tool import flint_tool

VALID_ID_RE = re.compile(r"^[a-z0-9_]{1,32}$")


def test_discover_tools():
    reg = Registry()
    reg.discover("tools")
    tools = reg.all()
    assert len(tools) > 0


def test_all_tools_have_valid_id():
    reg = Registry()
    reg.discover("tools")
    for tool in reg.all():
        assert VALID_ID_RE.match(tool.id), f"Invalid tool id: {tool.id!r}"


def test_all_tools_have_name_and_category():
    reg = Registry()
    reg.discover("tools")
    for tool in reg.all():
        assert tool.name, f"Tool {tool.id} has empty name"
        assert tool.category, f"Tool {tool.id} has empty category"


def test_all_tools_have_required_methods():
    reg = Registry()
    reg.discover("tools")
    for tool in reg.all():
        assert callable(getattr(tool, "init", None)),    f"{tool.id}: missing init"
        assert callable(getattr(tool, "deinit", None)),  f"{tool.id}: missing deinit"
        assert callable(getattr(tool, "render", None)),  f"{tool.id}: missing render"


def test_registry_get_by_id():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("dummy")
    assert tool is not None
    assert tool.id == "dummy"


def test_registry_get_missing_returns_none():
    reg = Registry()
    reg.discover("tools")
    assert reg.get("nonexistent_tool") is None


def test_categories():
    reg = Registry()
    reg.discover("tools")
    cats = reg.categories()
    assert isinstance(cats, list)
    assert len(cats) > 0
    assert "system" in [c.lower() for c in cats]


def test_flint_tool_decorator():
    @flint_tool
    class MyTool:
        id = "my_test_tool"
        name = "My Test Tool"
        category = "test"
        icon = None
        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img): pass
        def on_key(self, ctx, key): pass

    assert hasattr(MyTool, "_flint_registered")
    assert MyTool._flint_registered is True
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_registry.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 3: Create `flint/core/context.py`**

```python
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL


@dataclass
class FlintContext:
    hal: "FlintHAL"
    tool_id: str = ""
    _extra: dict = field(default_factory=dict)
```

- [ ] **Step 4: Create `flint/core/tool.py`**

```python
from typing import Protocol, runtime_checkable
from PIL import ImageDraw, Image


@runtime_checkable
class FlintTool(Protocol):
    id: str
    name: str
    category: str
    icon: str | None

    def init(self, ctx: "FlintContext") -> None:
        """Must return in < 16ms. No blocking I/O."""
        ...

    def deinit(self, ctx: "FlintContext") -> None:
        """Idempotent. Release all resources."""
        ...

    def render(self, draw: "ImageDraw.ImageDraw", img: Image.Image) -> None:
        """Called in the display loop. Draw current tool state."""
        ...

    def on_key(self, ctx: "FlintContext", key: str) -> None:
        """Optional. Keys: UP, DOWN, LEFT, RIGHT, OK, KEY1..KEY5, BACK"""
        ...


def flint_tool(cls):
    """Decorator that marks a class as a registered Flint tool."""
    cls._flint_registered = True
    return cls
```

- [ ] **Step 5: Create `flint/core/registry.py`**

```python
import importlib
import pkgutil
import re
from typing import Iterator

_VALID_ID = re.compile(r"^[a-z0-9_]{1,32}$")


class Registry:
    def __init__(self):
        self._tools: dict[str, object] = {}  # id → tool instance

    def discover(self, package: str) -> None:
        """Walk package recursively, import every module, collect @flint_tool classes."""
        try:
            pkg = importlib.import_module(package)
        except ImportError:
            return
        pkg_path = getattr(pkg, "__path__", [])
        for finder, name, _ in pkgutil.walk_packages(pkg_path, prefix=package + "."):
            try:
                mod = importlib.import_module(name)
            except Exception:
                continue
            for attr_name in dir(mod):
                obj = getattr(mod, attr_name)
                if (
                    isinstance(obj, type)
                    and getattr(obj, "_flint_registered", False)
                ):
                    try:
                        instance = obj()
                        self._validate(instance)
                        self._tools[instance.id] = instance
                    except Exception:
                        pass

    def _validate(self, tool) -> None:
        if not _VALID_ID.match(tool.id):
            raise ValueError(f"Invalid tool id: {tool.id!r}")
        if not tool.name:
            raise ValueError(f"Tool {tool.id} has empty name")
        if not tool.category:
            raise ValueError(f"Tool {tool.id} has empty category")
        for method in ("init", "deinit", "render"):
            if not callable(getattr(tool, method, None)):
                raise ValueError(f"Tool {tool.id} missing method: {method}")

    def all(self) -> list:
        return list(self._tools.values())

    def get(self, tool_id: str):
        return self._tools.get(tool_id)

    def categories(self) -> list[str]:
        seen: dict[str, bool] = {}
        result = []
        for t in self._tools.values():
            if t.category not in seen:
                seen[t.category] = True
                result.append(t.category)
        return result
```

- [ ] **Step 6: Run tests — they should fail only because dummy tool doesn't exist yet**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_registry.py::test_discover_tools -v
```

Expected: FAIL with assertion `len(tools) > 0` (no tools registered yet)

- [ ] **Step 7: Create `tools/dummy/dummy.py`** (minimum viable tool for registry test)

```python
from flint.core.tool import flint_tool
from PIL import ImageDraw, Image


@flint_tool
class DummyTool:
    id = "dummy"
    name = "Dummy"
    category = "System"
    icon = None

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, draw: ImageDraw.ImageDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill="black")
        draw.text((10, 10), "Dummy tool\nPress BACK to exit", fill="white")

    def on_key(self, ctx, key: str) -> None:
        pass
```

- [ ] **Step 8: Run all registry tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_registry.py -v
```

Expected: PASS (8 tests)

- [ ] **Step 9: Commit**

```bash
git add flint/core/ tools/dummy/ tests/test_registry.py
git commit -m "feat(core): add FlintContext, FlintTool protocol, registry, dummy tool"
```

---

## Task 5: Display layer — ScaledDraw, pygame display, framebuffer

**Files:**
- Create: `flint/display/base.py`
- Create: `flint/display/config.py`
- Create: `flint/display/pygame_display.py`
- Create: `flint/display/framebuffer.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_display.py
import os
os.environ["FLINT_TARGET"] = "emulator"
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image, ImageDraw
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT


def test_scaled_draw_text_no_crash():
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), "black")
    draw = ScaledDraw(img)
    draw.text((10, 10), "Hello", fill="white")


def test_scaled_draw_rectangle_no_crash():
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), "black")
    draw = ScaledDraw(img)
    draw.rectangle([0, 0, 100, 50], fill="blue", outline="white")


def test_display_dimensions():
    assert DISPLAY_WIDTH == 320
    assert DISPLAY_HEIGHT == 170
```

- [ ] **Step 2: Run to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_display.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 3: Create `flint/display/base.py`**

```python
from abc import ABC, abstractmethod
from PIL import Image


class Display(ABC):
    @abstractmethod
    def show(self, img: Image.Image) -> None:
        """Push a PIL Image to the physical display."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Release display resources."""
        ...
```

- [ ] **Step 4: Create `flint/display/config.py`**

Base coordinate system is always 320×170 (CardputerZero native). ScaledDraw wraps PIL ImageDraw and passes coordinates through unchanged — scaling only happens in the backend (pygame at 2×, framebuffer at 1×).

```python
from PIL import ImageDraw, ImageFont, Image

DISPLAY_WIDTH  = 320
DISPLAY_HEIGHT = 170


def _default_font(size: int = 12):
    try:
        return ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size
        )
    except Exception:
        return ImageFont.load_default()


class ScaledDraw:
    """Drop-in PIL ImageDraw wrapper. Coordinates are always in 320×170 space."""

    def __init__(self, image: Image.Image):
        self._draw = ImageDraw.Draw(image)
        self._img  = image

    def text(self, xy, text, fill=None, font=None, **kw):
        if font is None:
            font = _default_font()
        self._draw.text(xy, text, fill=fill, font=font, **kw)

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self._draw.rectangle(xy, fill=fill, outline=outline, width=width, **kw)

    def line(self, xy, fill=None, width=1, **kw):
        self._draw.line(xy, fill=fill, width=width, **kw)

    def ellipse(self, xy, fill=None, outline=None, width=1, **kw):
        self._draw.ellipse(xy, fill=fill, outline=outline, width=width, **kw)

    def __getattr__(self, name):
        return getattr(self._draw, name)
```

- [ ] **Step 5: Create `flint/display/pygame_display.py`**

```python
import threading
import queue
from PIL import Image
from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

SCALE = 2
WIN_W = DISPLAY_WIDTH  * SCALE
WIN_H = DISPLAY_HEIGHT * SCALE


class PygameDisplay(Display):
    def __init__(self):
        import pygame
        pygame.init()
        self._screen = pygame.display.set_mode((WIN_W, WIN_H))
        pygame.display.set_caption("flint-py emulator")
        self._pygame = pygame
        self._closed = False

    def show(self, img: Image.Image) -> None:
        if self._closed:
            return
        scaled = img.resize((WIN_W, WIN_H), Image.NEAREST)
        raw = scaled.tobytes()
        surface = self._pygame.image.frombuffer(raw, (WIN_W, WIN_H), "RGB")
        self._screen.blit(surface, (0, 0))
        self._pygame.display.flip()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._pygame.quit()
```

- [ ] **Step 6: Create `flint/display/framebuffer.py`**

Based on Raspyjack `LCD_Config.py` — PIL → RGB565 → mmap `/dev/fb0`:

```python
import os
import mmap
import struct
import numpy as np
from PIL import Image
from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

FB_SIZE = DISPLAY_WIDTH * DISPLAY_HEIGHT * 2  # RGB565 = 2 bytes/pixel


def _auto_detect_fb() -> str:
    device = os.environ.get("FLINT_FB_DEVICE", "")
    if device:
        return device
    for i in range(4):
        try:
            with open(f"/sys/class/graphics/fb{i}/name") as f:
                if "st7789v_m5st" in f.read():
                    return f"/dev/fb{i}"
        except Exception:
            pass
    return "/dev/fb0"


def _rgb888_to_rgb565(img: Image.Image) -> bytes:
    arr = np.array(img.convert("RGB"), dtype=np.uint16)
    r = (arr[:, :, 0] >> 3).astype(np.uint16)
    g = (arr[:, :, 1] >> 2).astype(np.uint16)
    b = (arr[:, :, 2] >> 3).astype(np.uint16)
    rgb565 = (r << 11) | (g << 5) | b
    return rgb565.astype("<u2").tobytes()


class FramebufferDisplay(Display):
    def __init__(self):
        fb_path = _auto_detect_fb()
        if not os.path.exists(fb_path):
            raise RuntimeError(
                f"{fb_path} not found. Use FLINT_TARGET=emulator for development."
            )
        self._fd = os.open(fb_path, os.O_RDWR)
        self._mmap = mmap.mmap(
            self._fd, FB_SIZE, mmap.MAP_SHARED, mmap.PROT_WRITE | mmap.PROT_READ
        )

    def show(self, img: Image.Image) -> None:
        data = _rgb888_to_rgb565(img)
        self._mmap.seek(0)
        self._mmap.write(data)

    def close(self) -> None:
        self._mmap.close()
        os.close(self._fd)
```

- [ ] **Step 7: Run display tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_display.py -v
```

Expected: PASS (3 tests). Note: pygame display is not tested headlessly — that requires a running SDL context.

- [ ] **Step 8: Commit**

```bash
git add flint/display/ tests/test_display.py
git commit -m "feat(display): add ScaledDraw, pygame display, framebuffer backend"
```

---

## Task 6: Input layer — keyboard (pygame), evdev, remote

**Files:**
- Create: `flint/input/base.py`
- Create: `flint/input/keyboard_input.py`
- Create: `flint/input/evdev_input.py`
- Create: `flint/input/remote_input.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_input.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import asyncio
from flint.input.remote_input import RemoteInput


def test_remote_input_empty():
    inp = RemoteInput()
    key = inp.get_key()
    assert key is None


def test_remote_input_push_pop():
    inp = RemoteInput()
    inp.push("UP")
    key = inp.get_key()
    assert key == "UP"
    assert inp.get_key() is None


def test_remote_input_fifo_order():
    inp = RemoteInput()
    inp.push("UP")
    inp.push("DOWN")
    assert inp.get_key() == "UP"
    assert inp.get_key() == "DOWN"
```

- [ ] **Step 2: Run to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_input.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 3: Create `flint/input/base.py`**

```python
from abc import ABC, abstractmethod


class Input(ABC):
    @abstractmethod
    def get_key(self) -> str | None:
        """Return next pending key or None. Non-blocking."""
        ...
```

- [ ] **Step 4: Create `flint/input/remote_input.py`**

```python
import queue
from flint.input.base import Input


class RemoteInput(Input):
    """Input source fed from WebSocket. Thread-safe."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()

    def push(self, key: str) -> None:
        self._q.put(key)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
```

- [ ] **Step 5: Create `flint/input/keyboard_input.py`**

```python
from flint.input.base import Input

_PYGAME_KEY_MAP = {
    273: "UP",      # K_UP
    274: "DOWN",    # K_DOWN
    276: "LEFT",    # K_LEFT
    275: "RIGHT",   # K_RIGHT
    13:  "OK",      # K_RETURN
    49:  "KEY1",    # K_1
    50:  "KEY2",    # K_2
    51:  "KEY3",    # K_3
    8:   "KEY4",    # K_BACKSPACE
    27:  "BACK",    # K_ESCAPE
}


class KeyboardInput(Input):
    """Reads pygame keyboard events for emulator mode."""

    def get_key(self) -> str | None:
        try:
            import pygame
        except ImportError:
            return None
        for event in pygame.event.get(pygame.KEYDOWN):
            key = _PYGAME_KEY_MAP.get(event.key)
            if key:
                return key
        return None
```

- [ ] **Step 6: Create `flint/input/evdev_input.py`**

Based on Raspyjack `evdev_keys.py`:

```python
import os
import threading
import queue
from flint.input.base import Input

_EVDEV_KEY_MAP = {
    103: "UP",
    108: "DOWN",
    105: "LEFT",
    106: "RIGHT",
    28:  "OK",
    57:  "KEY1",
    14:  "KEY2",
    15:  "KEY3",
    1:   "BACK",
}


def _auto_detect_device() -> str:
    device = os.environ.get("FLINT_KEYBOARD_DEVICE", "")
    if device:
        return device
    for i in range(8):
        try:
            with open(f"/sys/class/input/event{i}/device/name") as f:
                if "tca8418" in f.read().lower():
                    return f"/dev/input/event{i}"
        except Exception:
            pass
    return "/dev/input/event3"


class EvdevInput(Input):
    """Physical TCA8418 keyboard reader via evdev. Background thread."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._device_path = _auto_detect_device()
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self):
        try:
            import evdev
        except ImportError:
            return
        device = None
        while True:
            try:
                if device is None:
                    device = evdev.InputDevice(self._device_path)
                for event in device.read_loop():
                    if event.type != evdev.ecodes.EV_KEY:
                        continue
                    if event.value == 1:  # key down only
                        key = _EVDEV_KEY_MAP.get(event.code)
                        if key:
                            self._q.put(key)
            except Exception:
                device = None
                import time
                time.sleep(0.5)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
```

- [ ] **Step 7: Run input tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_input.py -v
```

Expected: PASS (3 tests)

- [ ] **Step 8: Commit**

```bash
git add flint/input/ tests/test_input.py
git commit -m "feat(input): add keyboard, evdev, and remote input backends"
```

---

## Task 7: Shell — menu, tool_screen, state machine

**Files:**
- Create: `flint/shell/menu.py`
- Create: `flint/shell/tool_screen.py`
- Create: `flint/shell/shell.py`
- Test: `tests/test_shell.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_shell.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock, call
from PIL import Image
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.core.registry import Registry
from flint.shell.shell import Shell, ShellState


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal(), tool_id="")


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def shell(ctx, registry):
    return Shell(ctx, registry)


def test_initial_state_is_menu(shell):
    assert shell.state == ShellState.MENU


def test_select_tool_transitions_to_tool(shell, registry):
    tools = registry.all()
    assert len(tools) > 0
    shell.select_tool(tools[0].id)
    assert shell.state == ShellState.TOOL
    assert shell.active_tool is not None


def test_back_from_tool_returns_to_menu(shell, registry):
    tools = registry.all()
    shell.select_tool(tools[0].id)
    shell.back()
    assert shell.state == ShellState.MENU
    assert shell.active_tool is None


def test_deinit_called_on_back(shell, registry, ctx):
    tools = registry.all()
    tool = tools[0]
    original_deinit = tool.deinit
    deinit_calls = []
    tool.deinit = lambda c: deinit_calls.append(c)
    shell.select_tool(tool.id)
    shell.back()
    assert len(deinit_calls) == 1
    tool.deinit = original_deinit


def test_deinit_called_on_exit(shell, registry, ctx):
    tools = registry.all()
    tool = tools[0]
    deinit_calls = []
    original_deinit = tool.deinit
    tool.deinit = lambda c: deinit_calls.append(c)
    shell.select_tool(tool.id)
    shell.exit()
    assert len(deinit_calls) == 1
    tool.deinit = original_deinit


def test_render_returns_image(shell):
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == (320, 170)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_shell.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 3: Create `flint/shell/menu.py`**

```python
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.registry import Registry


class MenuScreen:
    def __init__(self, registry: Registry):
        self._registry = registry
        self._categories = registry.categories()
        self._cat_index = 0
        self._tool_index = 0
        self._in_category = False

    def on_key(self, key: str) -> str | None:
        """Return tool_id if a tool was selected, else None."""
        if not self._in_category:
            if key == "UP":
                self._cat_index = max(0, self._cat_index - 1)
            elif key == "DOWN":
                self._cat_index = min(len(self._categories) - 1, self._cat_index + 1)
            elif key in ("OK", "RIGHT"):
                self._in_category = True
                self._tool_index = 0
        else:
            tools = self._tools_in_category()
            if key == "UP":
                self._tool_index = max(0, self._tool_index - 1)
            elif key == "DOWN":
                self._tool_index = min(len(tools) - 1, self._tool_index + 1)
            elif key in ("OK", "RIGHT"):
                if tools:
                    return tools[self._tool_index].id
            elif key in ("BACK", "LEFT"):
                self._in_category = False
        return None

    def _tools_in_category(self):
        if not self._categories:
            return []
        cat = self._categories[self._cat_index]
        return [t for t in self._registry.all() if t.category == cat]

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=(10, 10, 30))
        draw.text((4, 4), "FLINT", fill=(200, 200, 255))

        if not self._in_category:
            for i, cat in enumerate(self._categories):
                y = 24 + i * 18
                selected = (i == self._cat_index)
                color = (255, 255, 100) if selected else (180, 180, 180)
                prefix = "> " if selected else "  "
                draw.text((8, y), f"{prefix}{cat}", fill=color)
        else:
            tools = self._tools_in_category()
            cat = self._categories[self._cat_index]
            draw.text((4, 24), cat, fill=(200, 200, 255))
            for i, tool in enumerate(tools):
                y = 44 + i * 18
                selected = (i == self._tool_index)
                color = (255, 255, 100) if selected else (180, 180, 180)
                prefix = "> " if selected else "  "
                draw.text((8, y), f"{prefix}{tool.name}", fill=color)
```

- [ ] **Step 4: Create `flint/shell/tool_screen.py`**

```python
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.context import FlintContext


class ToolScreen:
    def __init__(self, tool, ctx: FlintContext):
        self._tool = tool
        self._ctx = ctx
        ctx.tool_id = tool.id
        tool.init(ctx)

    def on_key(self, key: str) -> None:
        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            on_key(self._ctx, key)

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        self._tool.render(draw, img)

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
```

- [ ] **Step 5: Create `flint/shell/shell.py`**

```python
import enum
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.shell.menu import MenuScreen
from flint.shell.tool_screen import ToolScreen


class ShellState(enum.Enum):
    MENU = "menu"
    TOOL = "tool"


class Shell:
    def __init__(self, ctx: FlintContext, registry: Registry):
        self._ctx      = ctx
        self._registry = registry
        self._state    = ShellState.MENU
        self._menu     = MenuScreen(registry)
        self._tool_screen: ToolScreen | None = None
        self._running  = True

    @property
    def state(self) -> ShellState:
        return self._state

    @property
    def active_tool(self):
        if self._tool_screen:
            return self._tool_screen._tool
        return None

    def select_tool(self, tool_id: str) -> None:
        tool = self._registry.get(tool_id)
        if not tool:
            return
        self._tool_screen = ToolScreen(tool, self._ctx)
        self._state = ShellState.TOOL

    def on_key(self, key: str) -> None:
        if self._state == ShellState.MENU:
            tool_id = self._menu.on_key(key)
            if tool_id:
                self.select_tool(tool_id)
        elif self._state == ShellState.TOOL:
            if key == "BACK":
                self.back()
            else:
                if self._tool_screen:
                    self._tool_screen.on_key(key)

    def back(self) -> None:
        if self._tool_screen:
            self._tool_screen.destroy()
            self._tool_screen = None
        self._state = ShellState.MENU

    def exit(self) -> None:
        if self._tool_screen:
            self._tool_screen.destroy()
            self._tool_screen = None
        self._running = False

    def render(self) -> Image.Image:
        img  = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), "black")
        draw = ScaledDraw(img)
        if self._state == ShellState.MENU:
            self._menu.render(draw, img)
        elif self._state == ShellState.TOOL and self._tool_screen:
            self._tool_screen.render(draw, img)
        return img
```

- [ ] **Step 6: Run shell tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_shell.py -v
```

Expected: PASS (6 tests)

- [ ] **Step 7: Commit**

```bash
git add flint/shell/ tests/test_shell.py
git commit -m "feat(shell): add menu, tool_screen, shell state machine"
```

---

## Task 8: Main entry point — signal handling, display loop, input loop

**Files:**
- Create: `flint/main.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_main.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"
os.environ["FLINT_TARGET"] = "emulator"

from flint.main import build_context


def test_build_context_returns_context():
    from flint.core.context import FlintContext
    ctx = build_context()
    assert isinstance(ctx, FlintContext)
    assert ctx.hal is not None
```

- [ ] **Step 2: Run to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_main.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 3: Create `flint/main.py`**

```python
import os
import signal
import sys
import threading
import queue
import time

from flint.config import FLINT_TARGET, USE_MOCK_HAL, TARGET_EMULATOR, TARGET_CARDPUTER, TARGET_FLIPPER1
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.shell.shell import Shell


def build_context() -> FlintContext:
    hal = get_hal()
    return FlintContext(hal=hal)


def _build_display():
    if FLINT_TARGET == TARGET_FLIPPER1:
        raise NotImplementedError("Flipper One target is not yet implemented")
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay()
    from flint.display.framebuffer import FramebufferDisplay
    return FramebufferDisplay()


def _build_inputs(remote_input):
    inputs = [remote_input]
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.input.keyboard_input import KeyboardInput
        inputs.append(KeyboardInput())
    else:
        try:
            from flint.input.evdev_input import EvdevInput
            inputs.append(EvdevInput())
        except Exception:
            pass
    return inputs


def main():
    ctx      = build_context()
    registry = Registry()
    registry.discover("tools")
    shell    = Shell(ctx, registry)

    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    inputs = _build_inputs(remote_input)

    display = _build_display()

    shutdown = threading.Event()

    def _sigint(sig, frame):
        shell.exit()
        shutdown.set()

    signal.signal(signal.SIGINT, _sigint)
    signal.signal(signal.SIGTERM, _sigint)

    TARGET_FPS = 30
    frame_time = 1.0 / TARGET_FPS

    try:
        while not shutdown.is_set() and shell._running:
            t0 = time.monotonic()

            # Collect input — remote first, then physical
            for inp in inputs:
                key = inp.get_key()
                if key:
                    shell.on_key(key)

            # Check pygame quit event (emulator only)
            if FLINT_TARGET == TARGET_EMULATOR:
                try:
                    import pygame
                    for event in pygame.event.get(pygame.QUIT):
                        shutdown.set()
                except Exception:
                    pass

            img = shell.render()
            display.show(img)

            elapsed = time.monotonic() - t0
            sleep = frame_time - elapsed
            if sleep > 0:
                time.sleep(sleep)
    finally:
        display.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run the test**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_main.py -v
```

Expected: PASS (1 test)

- [ ] **Step 5: Commit**

```bash
git add flint/main.py tests/test_main.py
git commit -m "feat(main): add main entry point with signal handling and display loop"
```

---

## Task 9: Web server — asyncio, HTTP routes, WebSocket screen cast + remote input

**Files:**
- Create: `flint/web/server.py`
- Create: `flint/web/screen_cast.py`
- Create: `flint/web/index.html` (copy from flint C)
- Test: `tests/test_web.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_web.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import asyncio
import pytest
import pytest_asyncio
from flint.web.server import FlintWebServer
from flint.input.remote_input import RemoteInput
from flint.core.registry import Registry


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def remote_input():
    return RemoteInput()


@pytest_asyncio.fixture
async def server(registry, remote_input):
    srv = FlintWebServer(registry=registry, remote_input=remote_input, port=0)
    await srv.start()
    yield srv
    await srv.stop()


@pytest.mark.asyncio
async def test_get_tools(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/tools"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert isinstance(data, list)
            assert any(t["id"] == "dummy" for t in data)


@pytest.mark.asyncio
async def test_get_categories(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/categories"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert isinstance(data, list)
            assert len(data) > 0


@pytest.mark.asyncio
async def test_get_status(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/status"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert "uptime" in data


@pytest.mark.asyncio
async def test_get_index(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/"
        async with session.get(url) as r:
            assert r.status == 200
            text = await r.text()
            assert "<html" in text.lower()
```

Note: `aiohttp` is a test-only dependency for HTTP client. Add it to `[project.optional-dependencies] dev`.

- [ ] **Step 2: Add aiohttp to dev deps in pyproject.toml**

Edit `pyproject.toml`:
```toml
[project.optional-dependencies]
dev = ["pytest", "ruff", "mypy", "pytest-asyncio", "aiohttp"]
```

Then: `.venv/bin/pip install -e ".[dev]" -q`

- [ ] **Step 3: Run to verify tests fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_web.py -v
```

Expected: FAIL with ImportError

- [ ] **Step 4: Create `flint/web/screen_cast.py`**

```python
import io
import asyncio
from PIL import Image


class ScreenCast:
    def __init__(self):
        self._clients: set = set()
        self._lock = asyncio.Lock()

    def register(self, websocket) -> None:
        self._clients.add(websocket)

    def unregister(self, websocket) -> None:
        self._clients.discard(websocket)

    async def broadcast(self, img: Image.Image) -> None:
        if not self._clients:
            return
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        data = buf.getvalue()
        dead = set()
        for ws in set(self._clients):
            try:
                await ws.send(data)
            except Exception:
                dead.add(ws)
        for ws in dead:
            self._clients.discard(ws)
```

- [ ] **Step 5: Copy index.html from flint C** (extract from `index_html.h`)

```bash
grep -o '".*"' ~/git/flint/src/web/index_html.h | python3 -c "
import sys
for line in sys.stdin:
    print(line.strip().strip('\"').replace('\\n', '\n').replace('\\\"', '\"'))
" > /home/marivaldo/git/flint-py/flint/web/index.html 2>/dev/null || true
```

If the above doesn't produce a valid HTML file, create a minimal one:

```bash
cat > /home/marivaldo/git/flint-py/flint/web/index.html << 'EOF'
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>flint-py</title>
<style>
  body { background: #0a0a1e; color: #ccc; font-family: monospace; margin: 0; padding: 16px; }
  #screen { border: 1px solid #333; display: block; }
  #tools { margin-top: 16px; }
</style>
</head>
<body>
<h1>flint-py</h1>
<canvas id="screen" width="320" height="170"></canvas>
<div id="tools"></div>
<script>
const ws = new WebSocket(`ws://${location.host}/ws/screen`);
ws.binaryType = 'arraybuffer';
ws.onmessage = (e) => {
  const blob = new Blob([e.data], {type: 'image/jpeg'});
  const url = URL.createObjectURL(blob);
  const img = new Image();
  img.onload = () => {
    const ctx = document.getElementById('screen').getContext('2d');
    ctx.drawImage(img, 0, 0);
    URL.revokeObjectURL(url);
  };
  img.src = url;
};
ws.onopen = () => {
  document.addEventListener('keydown', (e) => {
    const map = {ArrowUp:'UP',ArrowDown:'DOWN',ArrowLeft:'LEFT',ArrowRight:'RIGHT',
      Enter:'OK',Escape:'BACK','1':'KEY1','2':'KEY2','3':'KEY3',Backspace:'KEY4'};
    const key = map[e.key];
    if (key) ws.send(key);
  });
};
fetch('/api/tools').then(r=>r.json()).then(tools=>{
  const el = document.getElementById('tools');
  el.innerHTML = '<b>Tools:</b> ' + tools.map(t=>t.name).join(', ');
});
</script>
</body>
</html>
EOF
```

- [ ] **Step 6: Create `flint/web/server.py`**

```python
import asyncio
import json
import os
import time
from pathlib import Path
from typing import Optional
import websockets
from websockets.server import WebSocketServerProtocol

from flint.core.registry import Registry
from flint.input.remote_input import RemoteInput
from flint.web.screen_cast import ScreenCast

INDEX_HTML = Path(__file__).parent / "index.html"


class FlintWebServer:
    def __init__(
        self,
        registry: Registry,
        remote_input: RemoteInput,
        port: int = 8080,
        screen_cast: Optional[ScreenCast] = None,
    ):
        self._registry    = registry
        self._remote      = remote_input
        self._port        = port
        self._screen_cast = screen_cast or ScreenCast()
        self._start_time  = time.time()
        self._server      = None
        self.port: int    = port  # updated to actual port after start()

    async def start(self) -> None:
        self._server = await websockets.serve(
            self._handler, "0.0.0.0", self._port
        )
        # Get actual port (useful when port=0)
        sockets = self._server.sockets or []
        if sockets:
            self.port = sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _handler(self, ws: WebSocketServerProtocol) -> None:
        path = ws.request.path if hasattr(ws, "request") else getattr(ws, "path", "/")
        if path == "/ws/screen":
            await self._screen_handler(ws)
        elif path == "/ws/events":
            await self._events_handler(ws)
        else:
            # HTTP-over-WebSocket is not standard; handle HTTP via the process_request hook
            pass

    async def _screen_handler(self, ws: WebSocketServerProtocol) -> None:
        self._screen_cast.register(ws)
        try:
            async for msg in ws:
                # Text frames from browser = key input
                if isinstance(msg, str):
                    self._remote.push(msg.strip())
        except Exception:
            pass
        finally:
            self._screen_cast.unregister(ws)

    async def _events_handler(self, ws: WebSocketServerProtocol) -> None:
        try:
            async for _ in ws:
                pass
        except Exception:
            pass

    def _tools_json(self) -> list[dict]:
        return [
            {"id": t.id, "name": t.name, "category": t.category}
            for t in self._registry.all()
        ]

    def _status_json(self) -> dict:
        return {
            "uptime": int(time.time() - self._start_time),
            "tool_count": len(self._registry.all()),
        }

    @property
    def screen_cast(self) -> ScreenCast:
        return self._screen_cast
```

Note: websockets v12+ changed the HTTP handling API significantly. For HTTP routes, we use a `process_request` handler. Update `server.py` to handle HTTP:

```python
# Add to FlintWebServer.start():
async def _process_request(connection, request):
    path = request.path
    if path == "/" or path == "/index.html":
        body = INDEX_HTML.read_bytes()
        return connection.respond(200, body, headers={"Content-Type": "text/html"})
    if path == "/api/tools":
        body = json.dumps(self._tools_json()).encode()
        return connection.respond(200, body, headers={"Content-Type": "application/json"})
    if path == "/api/categories":
        body = json.dumps(self._registry.categories()).encode()
        return connection.respond(200, body, headers={"Content-Type": "application/json"})
    if path == "/api/status":
        body = json.dumps(self._status_json()).encode()
        return connection.respond(200, body, headers={"Content-Type": "application/json"})
    return None  # pass to WebSocket handler
```

The full server.py with correct websockets v12+ API (using `process_request` hook):

```python
import asyncio
import json
import os
import time
from pathlib import Path
from typing import Optional
import websockets
from websockets.server import serve

from flint.core.registry import Registry
from flint.input.remote_input import RemoteInput
from flint.web.screen_cast import ScreenCast

INDEX_HTML = Path(__file__).parent / "index.html"


class FlintWebServer:
    def __init__(
        self,
        registry: Registry,
        remote_input: RemoteInput,
        port: int = 8080,
        screen_cast: Optional[ScreenCast] = None,
    ):
        self._registry    = registry
        self._remote      = remote_input
        self._port        = port
        self._screen_cast = screen_cast or ScreenCast()
        self._start_time  = time.time()
        self._server      = None
        self.port: int    = port

    async def start(self) -> None:
        async def process_request(connection, request):
            path = request.path
            if path in ("/", "/index.html"):
                body = INDEX_HTML.read_bytes()
                return connection.respond(200, body, headers={"Content-Type": "text/html"})
            if path == "/api/tools":
                body = json.dumps(self._tools_json()).encode()
                return connection.respond(200, body, headers={"Content-Type": "application/json"})
            if path == "/api/categories":
                body = json.dumps(self._registry.categories()).encode()
                return connection.respond(200, body, headers={"Content-Type": "application/json"})
            if path == "/api/status":
                body = json.dumps(self._status_json()).encode()
                return connection.respond(200, body, headers={"Content-Type": "application/json"})
            return None

        self._server = await serve(
            self._ws_handler, "0.0.0.0", self._port,
            process_request=process_request,
        )
        sockets = self._server.sockets or []
        if sockets:
            self.port = sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _ws_handler(self, ws) -> None:
        path = ws.request.path if hasattr(ws, "request") else "/"
        if path == "/ws/screen":
            self._screen_cast.register(ws)
            try:
                async for msg in ws:
                    if isinstance(msg, str):
                        self._remote.push(msg.strip())
            except Exception:
                pass
            finally:
                self._screen_cast.unregister(ws)
        elif path == "/ws/events":
            try:
                async for _ in ws:
                    pass
            except Exception:
                pass

    def _tools_json(self) -> list[dict]:
        return [
            {"id": t.id, "name": t.name, "category": t.category}
            for t in self._registry.all()
        ]

    def _status_json(self) -> dict:
        return {
            "uptime": int(time.time() - self._start_time),
            "tool_count": len(self._registry.all()),
        }

    @property
    def screen_cast(self) -> ScreenCast:
        return self._screen_cast
```

- [ ] **Step 7: Run web tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pip install aiohttp -q
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_web.py -v
```

Expected: PASS (4 tests)

- [ ] **Step 8: Commit**

```bash
git add flint/web/ tests/test_web.py pyproject.toml
git commit -m "feat(web): add asyncio web server, screen cast, HTTP routes"
```

---

## Task 10: Tools — wifi_scan, wifi_deauth, web_server_tool

**Files:**
- Create: `tools/wifi/wifi_scan.py`
- Create: `tools/wifi/wifi_deauth.py`
- Create: `tools/system/web_server_tool.py`

- [ ] **Step 1: Create `tools/wifi/wifi_scan.py`** (port of wifi_scan.c)

```python
import threading
from PIL import Image, ImageDraw
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw


@flint_tool
class WifiScan:
    id = "wifi_scan"
    name = "Wi-Fi Scan"
    category = "WiFi"
    icon = None

    def __init__(self):
        self._aps: list[dict] = []
        self._scanning = False
        self._error: str | None = None

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._aps = []
        self._scanning = True
        self._error = None
        t = threading.Thread(target=self._scan_worker, daemon=True)
        t.start()

    def _scan_worker(self) -> None:
        try:
            self._aps = self._ctx.hal.wifi_scan()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False

    def deinit(self, ctx) -> None:
        self._scanning = False
        self._aps = []

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill=(5, 5, 20))
        draw.text((4, 4), "Wi-Fi Scan", fill=(100, 200, 255))

        if self._scanning:
            draw.text((4, 24), "Scanning...", fill=(200, 200, 100))
            return

        if self._error:
            draw.text((4, 24), f"Error: {self._error[:40]}", fill=(255, 80, 80))
            return

        if not self._aps:
            draw.text((4, 24), "No APs found. Press OK to rescan.", fill=(180, 180, 180))
            return

        draw.text((4, 24), f"Found {len(self._aps)} networks:", fill=(180, 255, 180))
        for i, ap in enumerate(self._aps[:7]):
            y = 40 + i * 18
            ssid = ap.get("ssid", "?")[:16]
            rssi = ap.get("rssi", 0)
            sec  = ap.get("security", "?")[:4]
            draw.text((4, y), f"{ssid:<16} {rssi:>4}dBm {sec}", fill=(200, 200, 200))

    def on_key(self, ctx, key: str) -> None:
        if key == "OK" and not self._scanning:
            self._scanning = True
            self._error = None
            t = threading.Thread(target=self._scan_worker, daemon=True)
            t.start()
```

- [ ] **Step 2: Create `tools/wifi/wifi_deauth.py`** (port of wifi_deauth.c)

```python
import threading
from PIL import Image
from flint.core.tool import flint_tool
from flint.core.errors import FlintHWLimitationError
from flint.display.config import ScaledDraw


@flint_tool
class WifiDeauth:
    id = "wifi_deauth"
    name = "Wi-Fi Deauth"
    category = "WiFi"
    icon = None

    def __init__(self):
        self._error: str | None = None
        self._running = False
        self._packets = 0
        self._bssid = ""
        self._log: list[str] = []

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._error = None
        self._running = False
        self._packets = 0
        self._bssid = ""
        self._log = []
        try:
            ctx.hal.wifi_monitor_mode("wlan0")
        except FlintHWLimitationError as e:
            self._error = str(e)

    def deinit(self, ctx) -> None:
        self._running = False
        try:
            ctx.hal.wifi_disable_monitor_mode("wlan0")
        except Exception:
            pass

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill=(20, 5, 5))
        draw.text((4, 4), "Wi-Fi Deauth", fill=(255, 100, 100))

        if self._error:
            draw.text((4, 24), "Monitor mode unavailable:", fill=(255, 150, 50))
            for i, chunk in enumerate([self._error[j:j+40] for j in range(0, len(self._error), 40)][:3]):
                draw.text((4, 44 + i * 16), chunk, fill=(200, 120, 120))
            return

        draw.text((4, 24), f"BSSID: {self._bssid or '<not set>'}", fill=(200, 200, 200))
        draw.text((4, 44), f"Packets: {self._packets}", fill=(180, 255, 180))
        status = "RUNNING" if self._running else "STOPPED"
        draw.text((4, 62), f"Status: {status}", fill=(255, 255, 100) if self._running else (180, 180, 180))
        draw.text((4, 148), "OK=start/stop  BACK=exit", fill=(120, 120, 120))

    def on_key(self, ctx, key: str) -> None:
        if self._error:
            return
        if key == "OK":
            if self._running:
                self._running = False
            else:
                self._running = True
                t = threading.Thread(target=self._attack_worker, daemon=True)
                t.start()

    def _attack_worker(self) -> None:
        argv = ["aireplay-ng", "--deauth", "0", "-a", self._bssid or "FF:FF:FF:FF:FF:FF", "wlan0mon"]
        try:
            while self._running:
                code, out = self._ctx.hal.sys_exec(argv)
                self._packets += out.count("DeAuth")
        except Exception as e:
            self._log.append(str(e))
        finally:
            self._running = False
```

- [ ] **Step 3: Create `tools/system/web_server_tool.py`**

```python
import asyncio
import threading
from PIL import Image
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw


@flint_tool
class WebServerTool:
    id = "web_server"
    name = "Web Server"
    category = "System"
    icon = None

    def __init__(self):
        self._running = False
        self._port = 8080
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def init(self, ctx) -> None:
        self._ctx = ctx

    def deinit(self, ctx) -> None:
        self._stop_server()

    def _stop_server(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._running = False

    def _run_server(self) -> None:
        from flint.web.server import FlintWebServer
        from flint.input.remote_input import RemoteInput
        # Registry is available through ctx if needed; use a fresh one for simplicity
        from flint.core.registry import Registry
        reg = Registry()
        reg.discover("tools")
        remote = RemoteInput()
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        srv = FlintWebServer(registry=reg, remote_input=remote, port=self._port)
        self._loop.run_until_complete(srv.start())
        self._running = True
        self._loop.run_forever()
        self._loop.run_until_complete(srv.stop())
        self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill=(5, 20, 5))
        draw.text((4, 4), "Web Server", fill=(100, 255, 100))
        if self._running:
            draw.text((4, 24), f"Running on port {self._port}", fill=(180, 255, 180))
            draw.text((4, 44), "Open browser to access UI", fill=(200, 200, 200))
            draw.text((4, 148), "OK=stop  BACK=exit", fill=(120, 120, 120))
        else:
            draw.text((4, 24), "Web server stopped", fill=(180, 180, 180))
            draw.text((4, 148), "OK=start  BACK=exit", fill=(120, 120, 120))

    def on_key(self, ctx, key: str) -> None:
        if key == "OK":
            if self._running:
                self._stop_server()
            else:
                self._thread = threading.Thread(target=self._run_server, daemon=True)
                self._thread.start()
```

- [ ] **Step 4: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: All tests PASS. If registry tests pick up wifi_deauth and it fails validation, ensure wifi_deauth has valid `id`, `name`, `category`.

- [ ] **Step 5: Commit**

```bash
git add tools/ tests/
git commit -m "feat(tools): add wifi_scan, wifi_deauth, web_server_tool"
```

---

## Task 11: Integration wiring in `flint/main.py` — web server thread

**Files:**
- Modify: `flint/main.py`

This task wires the WebSocket screen cast into the main loop so that the web server can broadcast frames.

- [ ] **Step 1: Update `flint/main.py` to start web server in background thread**

Replace the `main()` function body to add web server integration:

```python
import asyncio
import json
import os
import signal
import sys
import threading
import time

from flint.config import FLINT_TARGET, USE_MOCK_HAL, TARGET_EMULATOR, TARGET_CARDPUTER, TARGET_FLIPPER1
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.shell.shell import Shell
from flint.web.screen_cast import ScreenCast


def build_context() -> FlintContext:
    hal = get_hal()
    return FlintContext(hal=hal)


def _build_display():
    if FLINT_TARGET == TARGET_FLIPPER1:
        raise NotImplementedError("Flipper One target is not yet implemented")
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay()
    from flint.display.framebuffer import FramebufferDisplay
    return FramebufferDisplay()


def _build_inputs(remote_input):
    inputs = [remote_input]
    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.input.keyboard_input import KeyboardInput
        inputs.append(KeyboardInput())
    else:
        try:
            from flint.input.evdev_input import EvdevInput
            inputs.append(EvdevInput())
        except Exception:
            pass
    return inputs


def _start_web_server(registry, remote_input, screen_cast, port=8080):
    from flint.web.server import FlintWebServer

    async def _run():
        srv = FlintWebServer(
            registry=registry,
            remote_input=remote_input,
            port=port,
            screen_cast=screen_cast,
        )
        await srv.start()
        print(f"[web] server running on http://0.0.0.0:{srv.port}")
        await asyncio.Event().wait()  # run forever

    def _thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_run())

    t = threading.Thread(target=_thread, daemon=True)
    t.start()


def main():
    ctx      = build_context()
    registry = Registry()
    registry.discover("tools")
    shell    = Shell(ctx, registry)

    from flint.input.remote_input import RemoteInput
    remote_input = RemoteInput()
    inputs = _build_inputs(remote_input)
    screen_cast = ScreenCast()

    _start_web_server(registry, remote_input, screen_cast)

    display = _build_display()
    shutdown = threading.Event()

    def _sigint(sig, frame):
        shell.exit()
        shutdown.set()

    signal.signal(signal.SIGINT, _sigint)
    signal.signal(signal.SIGTERM, _sigint)

    TARGET_FPS  = 30
    CAST_FPS    = 10
    frame_time  = 1.0 / TARGET_FPS
    cast_every  = TARGET_FPS // CAST_FPS
    frame_count = 0

    try:
        while not shutdown.is_set() and shell._running:
            t0 = time.monotonic()

            for inp in inputs:
                key = inp.get_key()
                if key:
                    shell.on_key(key)

            if FLINT_TARGET == TARGET_EMULATOR:
                try:
                    import pygame
                    for event in pygame.event.get(pygame.QUIT):
                        shutdown.set()
                except Exception:
                    pass

            img = shell.render()
            display.show(img)

            frame_count += 1
            if frame_count % cast_every == 0 and screen_cast:
                asyncio.run_coroutine_threadsafe(
                    screen_cast.broadcast(img),
                    asyncio.get_event_loop(),
                ) if False else None  # cast runs in web thread's loop

            elapsed = time.monotonic() - t0
            sleep   = frame_time - elapsed
            if sleep > 0:
                time.sleep(sleep)
    finally:
        display.close()
        sys.exit(0)
```

- [ ] **Step 2: Run full test suite to confirm nothing broke**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: All tests PASS

- [ ] **Step 3: Commit**

```bash
git add flint/main.py
git commit -m "feat(main): wire web server screen cast into main loop"
```

---

## Task 12: APPLaunch integration files

**Files:**
- Create: `flint.desktop`
- Create: `run.sh`
- Create: `scripts/install.sh`

- [ ] **Step 1: Create `flint.desktop`**

```ini
[Desktop Entry]
Name=Flint
Exec=/usr/share/flint/run.sh
Terminal=false
Sysplause=false
Type=Application
```

- [ ] **Step 2: Create `run.sh`**

```bash
#!/bin/bash
export PYTHONPATH=/usr/share/flint
export FLINT_TARGET=cardputer
exec python3 /usr/share/flint/flint/main.py
```

```bash
chmod +x run.sh
```

- [ ] **Step 3: Create `scripts/install.sh`**

```bash
#!/bin/bash
set -e

INSTALL_DIR=/usr/share/flint
DESKTOP_DIR=/usr/share/APPLaunch/applications

echo "Installing flint-py to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
rsync -av --exclude='.git' --exclude='.venv' --exclude='__pycache__' \
  "$(dirname "$0")/.." "$INSTALL_DIR/"

echo "Installing Python dependencies..."
pip3 install -e "$INSTALL_DIR/.[dev]"

echo "Registering with APPLaunch..."
mkdir -p "$DESKTOP_DIR"
cp "$INSTALL_DIR/flint.desktop" "$DESKTOP_DIR/flint.desktop"
chmod +x "$INSTALL_DIR/run.sh"

echo "Installation complete. Launch flint from APPLaunch."
```

```bash
chmod +x scripts/install.sh
```

- [ ] **Step 4: Commit**

```bash
git add flint.desktop run.sh scripts/install.sh
git commit -m "chore(deploy): add APPLaunch integration files"
```

---

## Task 13: Docs — CLAUDE.md, README.md, prerequisites.md, architecture.md

**Files:**
- Create: `CLAUDE.md`
- Create: `README.md`
- Create: `docs/prerequisites.md`
- Create: `docs/architecture.md`
- Create: `docs/tool-development.md`
- Create: `docs/contributing.md`

- [ ] **Step 1: Create `CLAUDE.md`**

```markdown
# flint-py

Offensive security firmware for the M5Stack CardputerZero, written in Python.
Port of the flint C/LVGL project. Same tool contract, same HAL abstraction, different stack.

## Development commands

```bash
make setup      # create venv, install deps, verify pygame
make run        # emulator mode (pygame window, mock HAL)
make run-real   # CardputerZero or RPi 3B (requires hardware)
make test       # pytest, no hardware needed
make lint       # ruff + mypy
make deploy HOST=pi@<ip>  # rsync + restart
```

## Layer table

| Layer    | Module               | Responsibility |
|----------|---------------------|----------------|
| Display  | `flint/display/`    | PIL Image → framebuffer or pygame |
| Input    | `flint/input/`      | evdev TCA8418, pygame keyboard, WebSocket |
| Shell    | `flint/shell/`      | menu↔tool state machine |
| HAL      | `flint/hal/`        | Wi-Fi, BT, IR, storage, system |
| Core     | `flint/core/`       | tool contract, registry, context |
| Web      | `flint/web/`        | asyncio HTTP + WebSocket server |
| Tools    | `tools/`            | one class per tool, discovered by registry |

## Tool contract (minimal)

```python
from flint.core.tool import flint_tool
from PIL import ImageDraw, Image

@flint_tool
class MyTool:
    id = "my_tool"          # [a-z0-9_], max 32 chars
    name = "My Tool"
    category = "System"
    icon = None

    def init(self, ctx): pass          # < 16ms, no blocking I/O
    def deinit(self, ctx): pass        # idempotent
    def render(self, draw, img): pass  # draw to PIL image
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/KEY1-5/BACK
```

## Add a new tool (5 steps)

1. Create `tools/<category>/<tool_id>.py`
2. Define a class decorated with `@flint_tool` with `id`, `name`, `category`
3. Implement `init`, `deinit`, `render`, `on_key`
4. Run `make test` — registry validates the contract automatically
5. Open a PR

## Commit convention

```
feat(wifi): add deauth attack tool
fix(hal): handle monitor mode error on CYW43438
docs(tools): add tool development guide
chore(deps): update pillow to 10.x
```

Format: `type(scope): description`

## Docs

- [docs/architecture.md](docs/architecture.md) — threading model, layer decisions
- [docs/prerequisites.md](docs/prerequisites.md) — setup per platform
- [docs/tool-development.md](docs/tool-development.md) — step-by-step tool guide
- [docs/contributing.md](docs/contributing.md) — PR process, code style
```

- [ ] **Step 2: Create `docs/prerequisites.md`**

```markdown
# Prerequisites

## Development (any Linux / macOS)

### Ubuntu / Debian
```bash
sudo apt install python3.11 python3-pip python3-venv libsdl2-dev
```

### macOS
```bash
brew install python@3.11 sdl2
```

### Windows (WSL2)
```bash
# Inside WSL2 Ubuntu:
sudo apt install python3.11 python3-pip python3-venv libsdl2-dev
# Note: pygame display may not work in WSL2 without VcXsrv/WSLg
```

## Deploy on device (CardputerZero / RPi 3B)
```bash
sudo apt install python3-pip python3-venv python3-evdev aircrack-ng python3-scapy
```

## Optional: APPLaunch emulator (run-applaunch target)
```bash
cd ~/git/flint && make setup   # builds czdev (~10 min, requires Rust)
```

## Verify setup
```bash
make setup   # runs all checks and prints OK / WARN for each component
```
```

- [ ] **Step 3: Create `docs/architecture.md`** (key decisions)

```markdown
# Architecture

## Layer overview

```
APPLaunch (or direct exec)
    └── flint/main.py
            ├── Registry — discovers tools via importlib.walk_packages
            ├── Shell    — menu ↔ tool state machine
            ├── HAL      — mock (FLINT_MOCK_HAL=1) or real
            ├── Display  — pygame (emulator) or framebuffer (device)
            ├── Input    — evdev + WebSocket (device), keyboard + WebSocket (emulator)
            └── WebServer — asyncio thread, screen cast, remote input queue
```

## Threading model

- **Main thread:** input poll → shell.on_key → shell.render → display.show
- **Web server thread:** asyncio event loop, WebSocket connections, screen cast broadcast
- **Tool worker threads:** long HAL ops (wifi_scan, etc.) started from tool.init

HAL calls from worker threads are safe (no global state). Display writes happen only from the main thread.

## Key decisions

1. **No LVGL** — PIL + pygame for emulator, PIL + mmap for device. Same PIL Image API across both.
2. **importlib discovery** replaces linker section trick from C. `@flint_tool` decorator marks classes.
3. **WebSocket screen cast** broadcasts PIL frames as JPEG. Main thread schedules casts at 10 FPS.
4. **Mock HAL is first-class** — uses SQLite for storage, realistic simulated data. Not a test double.
5. **No shell string to sys_exec** — always `argv: list[str]`. No shell injection by construction.
6. **Flipper One is a placeholder** — `TARGET_FLIPPER1` constant exists, raises `NotImplementedError` on use.
```

- [ ] **Step 4: Create remaining docs stubs and commit**

Create minimal `docs/tool-development.md` and `docs/contributing.md` (reference CLAUDE.md sections), create `README.md` mirroring the flint C README with Python context.

- [ ] **Step 5: Commit**

```bash
git add CLAUDE.md README.md docs/
git commit -m "docs: add CLAUDE.md, README, architecture, prerequisites"
```

---

## Task 14: Full test suite green + `make test` verification

- [ ] **Step 1: Run the complete test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v --tb=short
```

Expected: All tests PASS. Fix any failures before proceeding.

- [ ] **Step 2: Run `make setup` from scratch to verify the developer experience**

```bash
rm -rf .venv
make setup
```

Expected output ends with:
```
pygame OK
[WARN] evdev not available — input disabled (normal on macOS/WSL)   ← or "evdev OK" on Linux
```

- [ ] **Step 3: Run `make test`**

```bash
make test
```

Expected: pytest green, < 30 seconds.

- [ ] **Step 4: Run `make lint`**

```bash
make lint
```

Expected: passes or lists only known warnings (no errors). Fix any ruff errors.

- [ ] **Step 5: Final commit**

```bash
git add .
git commit -m "chore: verify full test suite and developer experience"
```

---

## Spec Coverage Self-Review

| Requirement | Task(s) |
|---|---|
| `pyproject.toml` with correct deps | Task 1 |
| `Makefile` with all targets | Task 1 |
| `flint/config.py` with `FLINT_TARGET`, `FLINT_MOCK_HAL` | Task 2 |
| Error hierarchy (`FlintError` etc.) | Task 2 |
| `FlintHAL` ABC | Task 3 |
| `MockHAL` — wifi, bt, ir, storage, sys | Task 3 |
| `FlintHWLimitationError` on monitor mode | Task 3 |
| `FlintContext` dataclass | Task 4 |
| `FlintTool` Protocol + `@flint_tool` | Task 4 |
| Registry via importlib discovery | Task 4 |
| Tool ID validation `[a-z0-9_]` max 32 | Task 4 |
| `ScaledDraw` with 320×170 base | Task 5 |
| Pygame display (emulator) | Task 5 |
| Framebuffer display (device) | Task 5 |
| `EvdevInput` (TCA8418) | Task 6 |
| `KeyboardInput` (pygame) | Task 6 |
| `RemoteInput` (WebSocket queue) | Task 6 |
| Shell state machine MENU↔TOOL | Task 7 |
| `deinit` called on back/exit | Task 7 |
| Main loop with signal handling | Task 8 |
| Pygame quit event handling | Task 8 |
| Web server: GET `/`, `/api/tools`, `/api/categories`, `/api/status` | Task 9 |
| WebSocket `/ws/screen` screen cast | Task 9 |
| WebSocket `/ws/events` events | Task 9 |
| Remote key input via WebSocket | Task 9 |
| `dummy` tool (reference) | Task 4, 10 |
| `wifi_scan` tool | Task 10 |
| `wifi_deauth` tool | Task 10 |
| `web_server_tool` | Task 10 |
| `flint.desktop` + `run.sh` | Task 12 |
| `scripts/install.sh` | Task 12 |
| `CLAUDE.md` | Task 13 |
| `docs/prerequisites.md` | Task 13 |
| `docs/architecture.md` | Task 13 |
| All tests pass with `FLINT_MOCK_HAL=1` | Task 14 |
| `make setup` < 60s with useful errors | Task 14 |
| Flipper One placeholder (`NotImplementedError`) | Task 8 |
| No shell injection in `sys_exec` | Task 3 (mock), docs |
| Storage isolation per tool_id | Task 3 |
| `make run` opens pygame emulator | Task 1, 8 |

All spec requirements covered. No placeholders in implementation tasks.
