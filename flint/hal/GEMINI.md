# HAL Layer: Hardware Abstraction Guidelines

The HAL is one of three coordinated hardware ports (FlintHAL for radios/system/storage, Display for the panel, Input for keys). Tools must never call hardware drivers directly — always go through the appropriate HAL port via `flint_ctx`. All three ports follow the mock-first mandate.

## Mock-First Mandate

- Every function added to `flint/hal/base.py` (or other base classes) MUST have a corresponding implementation in `flint/hal/mock/`.
- Mock implementations must provide realistic simulated data (e.g., using SQLite or JSON fixtures) rather than just returning empty results.
- `FLINT_MOCK_HAL=1` is the default for development and CI.

## Security & Safety

- **No Shell Interpolation:** `hal_sys_exec` and similar functions must only accept `argv[]` as a list of strings. Never use `shell=True` or string formatting to build commands.
- **Thread Safety:** HAL implementations must be thread-safe, as they are frequently called from background worker threads initiated by tools.
- **Resource Management:** Ensure that hardware resources (e.g., Wi-Fi interfaces) are properly released in the real implementations, even if the calling process crashes.

## Implementation Patterns

- Prefer composition over deep inheritance for specialized HAL modules (e.g., Wi-Fi, BT).
- Use `flint/hal/factory.py` to instantiate the correct HAL implementation based on environment variables or hardware detection.
