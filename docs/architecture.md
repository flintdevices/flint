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
6. **Flipper One is a placeholder** — `TARGET_FLIPPERONE` constant exists, raises `NotImplementedError` on use.
