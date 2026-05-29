# Origin: Raspyjack → Flint

Python payloads for Raspberry Pi. Primary source tree: `payloads/`.
Same language as Flint — translation is mostly structural, not syntactic.

## Idiom translation table

| Raspyjack construct | Flint equivalent |
|--------------------|-----------------|
| `payloads/<category>/<script>.py` | `tools/<category>/<tool_id>.py` |
| `if __name__ == "__main__": main()` | `init(ctx)` launches worker thread |
| Top-level blocking code in `main()` | Worker thread body (`_worker`) |
| `print(text)` | `render()` draw OR `OutputScreen.push_line(text)` for streaming |
| `argparse.ArgumentParser()` params | YAML `params` + `ParamScreen` |
| `input("Press enter to continue")` | `on_key(ctx, "OK")` — wait for key press |
| `subprocess.run(["cmd", ...])` | `ShellTool` YAML or `hal.sys_exec(argv)` |
| `subprocess.Popen([...], stdout=PIPE)` streaming | `ShellTool._start_run()` pattern |
| `open(path, "w").write(data)` | `hal.storage_set(ctx, tool_id, key, value)` |
| `open(path, "r").read()` | `hal.storage_get(ctx, tool_id, key)` |
| `time.sleep(n)` in main loop | `time.sleep(n)` inside `_worker` — never in `init`/`render` |
| Global variables | Instance attributes in `__init__` |
| `signal.signal(SIGINT, handler)` | `deinit(ctx)` handles cleanup |
| `while True: ...` main loop | `while self._running: ...` in `_worker` |
| Class with `start()` / `stop()` methods | `init()` / `deinit()` |

## ShellTool vs direct port decision

Use **ShellTool** when:
- The script calls a binary (`subprocess.run(["aireplay-ng", ...])`)
- Params map cleanly to CLI flags
- Output is lines of text

Use **FlintTool** with worker thread when:
- The script contains significant Python logic beyond just calling a binary
- Real-time state (counters, live data) needs custom rendering
- The script uses threading itself

## Key source directories

- `payloads/wifi/` — WiFi attacks
- `payloads/bluetooth/` — BLE spam, MITM
- `payloads/reconnaissance/` — scanning and recon
- `payloads/network/` — network attacks (ARP, DHCP, NTLM)
- `payloads/credentials/` — credential capture
- `payloads/nfc_rfid/` — NFC read/write
- `payloads/sdr/` — SDR tools
- `payloads/usb/` — HID/BadUSB
- `payloads/evasion/` — MAC randomization
