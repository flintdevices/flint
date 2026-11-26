# HAL Layer: Hardware Abstraction Guidelines

The HAL is one of three coordinated hardware ports (FlintHAL for radios/system/storage, Display for the panel, Input for keys). Tools must never call hardware drivers directly — always go through the appropriate HAL port via `flint_ctx`. All three ports follow the mock-first mandate.

## Mock-First Mandate

- Every function added to `flint/hal/base.py` MUST have a corresponding implementation in `flint/hal/mock/`.
- Mocks must provide realistic simulated data (SQLite or JSON fixtures), not empty stubs or `None` returns.
- `FLINT_MOCK_HAL=1` is the default for development and CI. Tests always run with mocks.
- PRs that add HAL functions without a corresponding mock are rejected.

## Security & Safety

- **No shell interpolation:** `hal_sys_exec` and all subprocess calls must receive `argv[]` as a list of strings. Never use `shell=True` or f-strings to build command lines.
- **Thread safety:** HAL implementations must be safe for concurrent calls from tool worker threads.
- **Resource cleanup:** Hardware resources (Wi-Fi interfaces, file handles) must be released in real implementations even if the calling process crashes — use context managers or explicit teardown.

## Implementation Patterns

- `flint/hal/factory.py` selects real or mock based on `FLINT_MOCK_HAL` / `FLINT_TARGET` — do not bypass it.
- Prefer composition over deep inheritance for specialized HAL modules (Wi-Fi, BT, IR, etc.).
- Long HAL operations (scans, captures) must be non-blocking: start a worker thread from `tool.init()`, post results back to the main loop when done.

## Adding a new HAL function

1. Declare the function signature in `flint/hal/base.py`
2. Implement in `flint/hal/real/<module>.py`
3. Implement mock in `flint/hal/mock/<module>.py` with fixture data
4. Wire through `flint/hal/factory.py` if a new module
5. Run `make test` — HAL contract is validated automatically

## AppStore permission declarations

The CardputerZero AppStore validates `app-builder.json`'s `store.permissions` block against actual device usage — see the official [app development guidelines](https://cardputer.cc/#/documents/cp0-dev). When a new HAL function starts using the camera, microphone, IMU, network, or other declared-permission hardware, update `store.permissions` in `app-builder.json` to match; mismatched declarations are rejected on submission.

## Runtime privilege requirements

### Monitor mode (Wi-Fi)

`wifi_monitor_mode()` and `wifi_disable_monitor_mode()` always call the setuid
helpers `/usr/lib/flint/helpers/flint-iface-monitor` and `flint-iface-managed`
(see ADR-0006). flint itself stays unprivileged.

Do **not** route monitor mode through `airmon-ng`: it is a shell script that
exits with "Run it as root" on a UID check. File capabilities do not satisfy
that check (and the kernel ignores `setcap` on `#!` scripts anyway), so it can
never work for an unprivileged flint.

If the helper fails, `wifi_monitor_mode()` raises `FlintHWUnavailableError`
with the helper's output.

### IR transmit (LIRC) — kernel rules

`flint/hal/real/_lirc.py` talks to `/dev/lircN` directly. The kernel is strict and the failures are
terse (`EFAULT`, `EINVAL`), so these rules were each confirmed on a CardputerZero (kernel 6.18,
`gpio-ir-tx`) — do not "simplify" them away:

- **Carrier ioctl takes a pointer.** `LIRC_SET_SEND_CARRIER` is `_IOW(__u32)`: pass
  `struct.pack("=I", hz)`. A bare int is read as a userspace address → `EFAULT` (errno 14).
- **TX `write` is plain durations.** Alternating pulse/space in µs, no type bits. The
  `LIRC_MODE2_*` tags (`SPACE=0`, `PULSE=0x01000000`, `FREQUENCY=0x02000000`, …) exist only on the RX
  side — OR-ing them into a TX buffer makes the kernel read the tag bits as part of the duration
  (e.g. `0x02000000` is 33.5 s, far past the per-write limit below).
- **Odd sample count, starts and ends with a pulse.** An even count → `EINVAL`. IR databases end
  frames with a gap, so `pattern_to_durations` drops the trailing space (and zero-length padding).
- **≤ 500 ms of total duration per `write`** (499 ms passes, 501 ms → `EINVAL`, regardless of sample
  count) and ≤ 1024 samples. `split_for_kernel` cuts longer codes at inter-frame gaps
  (≥ 10 ms) and `lirc_send` sleeps the gap out between writes.
- **Device nodes are not stable.** lirc minors follow driver probe order, so `RealIrHAL` asks each
  `/dev/lirc*` for `LIRC_GET_FEATURES` (`CAN_SEND_PULSE` / `CAN_REC_MODE2`) instead of hardcoding
  `lirc0`/`lirc1`.
- **RX non-blocking reads can hit `EAGAIN`** before the `TIMEOUT` word arrives; `lirc_receive` waits
  for the rest of the burst instead of raising.
- **Duty cycle** (`duty_cycle` argument of `ir_send`, a fraction) is applied with
  `LIRC_SET_SEND_DUTY_CYCLE` as a percent; a driver without support (`ENOTTY`) is ignored.
- **Gaps beyond the uint16 pattern format** (> 65.5 ms inside a raw capture) are not representable in
  the HAL pattern; `tools/ir` splits such captures into `parts` and the caller sends each part and
  waits the exact gap in between.
