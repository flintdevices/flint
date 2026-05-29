# Origin: Bruce → Flint

Linux C++ firmware targeting ESP32 and RPi. Primary source tree: `src/modules/`.

## Idiom translation table

| Bruce construct | Flint equivalent |
|----------------|-----------------|
| `src/modules/<category>/<module>.cpp` | `tools/<category>/<tool_id>.py` |
| `run()` / `execute()` method body | Worker thread body (`_worker`) |
| `system("cmd arg1 arg2")` | `ShellTool` + YAML — never use `shell=True` |
| `popen("cmd", "r")` streaming | `ShellTool._start_run()` subprocess pattern |
| `sd_files/<category>/` assets | `tools/<category>/data/` directory |
| `display.println(text)` | `render()` → `draw.text(...)` |
| `drawMenu(options[])` | `ParamScreen` via ShellTool YAML params |
| `Interface::getInput()` blocking | `on_key(ctx, key)` handler — non-blocking |
| Module `setup()` | `init(ctx)` — must return in < 16ms |
| Module `teardown()` | `deinit(ctx)` — must be idempotent |
| `SD.open(path).readString()` | `hal.storage_get(ctx, tool_id, key)` |
| `preferences.getString(key)` | `hal.storage_get(ctx, tool_id, key)` |
| `preferences.putString(key, val)` | `hal.storage_set(ctx, tool_id, key, val)` |
| `delay(ms)` | `time.sleep(seconds)` inside worker thread only |

## Directory structure mapping

```
Bruce                          →  Flint
src/modules/wifi/deauth.cpp    →  tools/wifi/wifi_deauth.py
src/modules/ble/blespam.cpp    →  tools/ble/ble_spam.py
src/modules/rf/rfscan.cpp      →  tools/rf/rf_scan.py
src/modules/gps/gpstracker.cpp →  tools/system/gps_tracker.py
src/modules/ir/tvbgone.cpp     →  tools/ir/tvbgone.py
sd_files/infrared/             →  tools/ir/data/
sd_files/portals/              →  tools/wifi/data/portals/
```

## Key source files

- `src/modules/wifi/` — WiFi attack and recon modules
- `src/modules/ble/` — BLE spam and scan
- `src/modules/rf/` — RF SubGHz
- `src/modules/ir/` — IR transmit/receive
- `src/modules/gps/` — GPS tracker and wardriving
- `src/core/` — display, input, and menu infrastructure (for reference only)
