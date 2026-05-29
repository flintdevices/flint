# Origin: ESP32Marauder → Flint

ESP32 C++ firmware. Primary source tree: `esp32_marauder/`.

## Idiom translation table

| Marauder construct | Flint equivalent |
|-------------------|-----------------|
| `WiFiScan.cpp` method (e.g. `scanall()`) | HAL method `hal.wifi_*()` |
| `CommandLine.cpp` command + args | YAML `params` + `args_order` |
| `esp_wifi_scan_start()` + `esp_wifi_scan_get_results()` | `hal.wifi_scan() -> list[dict]` |
| `wifi_ap_record_t` struct fields | `dict` keys: `ssid`, `bssid`, `rssi`, `channel`, `security` |
| `Serial.println(text)` | `render()` → `draw.text(...)` |
| `display.drawString(x, y, text)` | `draw.text((x, y), text, fill=<THEME_TOKEN>, font=font)` |
| Global state variables | Instance attributes set in `__init__` |
| `loop()` / `update()` polling | `render()` reads instance state set by worker thread |
| SD card file read (`SD.open(path)`) | `hal.storage_get(ctx, tool_id, key)` |
| `settings.h` constants | YAML `default` values or Python module constants |
| `esp_timer_get_time()` / `millis()` | `time.perf_counter()` or `time.monotonic()` |
| `xTaskCreate(fn, ...)` FreeRTOS task | `threading.Thread(target=fn, daemon=True).start()` |
| `vTaskDelay(ms / portTICK_PERIOD_MS)` | `time.sleep(seconds)` inside worker thread |
| `Serial.printf("BSSID: %s", bssid)` | f-string in render: `f"BSSID: {bssid}"` |

## Hardware-only features

These Marauder features depend on ESP32 hardware and have no Linux equivalent.
Map them to Linux tools or mark `❌ Out of scope`:

| Marauder feature | Linux equivalent |
|-----------------|-----------------|
| Raw 802.11 injection (esp-idf) | `aireplay-ng` via ShellTool |
| `esp_wifi_set_promiscuous()` | `airmon-ng` + `tcpdump`/`scapy` |
| BLE via `esp_gap_ble_api` | `bluetoothctl` / `hcitool` via ShellTool |
| GPIO / hardware buttons | Not applicable in Linux target |
| TFT display driver | Handled by Flint display layer — not ported |

## Key source files

- `esp32_marauder/WiFiScan.cpp` — most WiFi/BLE/PMKID features
- `esp32_marauder/CommandLine.cpp` — CLI parameter patterns
- `esp32_marauder/GpsInterface.cpp` — GPS reading
- `esp32_marauder/settings.h` — constants and default values