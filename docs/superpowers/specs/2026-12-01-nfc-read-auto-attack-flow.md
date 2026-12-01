# NFC Read: auto-attack flow and the real concurrency bug it fixes (2026-12-01)

**Status:** implemented. Not a formal design spec reviewed up front -- a record of a
behavior change made at the user's explicit request, plus a root-cause finding
that came out of testing it, kept so neither gets lost.

## What changed

Before: Read scanned continuously and built a browsable list of every tag
seen (`UP`/`DOWN` to select, `OK` to open a detail screen). For a MIFARE
Classic tag, the detail screen had a manual "Attack" action (`KEY1`) to start
the dictionary attack (issue #224).

After, at the user's request (a Flipper-style flow): Read acts on the first
tag it sees. A MIFARE Classic tag goes straight into the dictionary attack --
no list, no manual step, with a "Card found — don't move it" message while it
runs. Any other tag type goes straight to the existing detail screen (UID,
NDEF summary, pages, Save). `BACK` from either result restarts scanning
instead of returning to a list, so tapping a second tag works without
backing out to Home first.

`tools/nfc/nfc.py`'s `_read_worker` now calls `_handle_found_tag(tag)` on the
first tag found and returns, instead of looping forever and appending to a
list. `_handle_found_tag` routes by SAK: `_MIFARE_CLASSIC_BLOCKS` membership
means `_start_classic_attack(tag)`; anything else sets `_screen =
"read_detail"`.

## The real-hardware bug this fixes: two threads driving the same chip

Testing the auto-attack flow surfaced a race in the *old* code that a quick
look wouldn't have caught, because it never showed up in the mock-HAL test
suite (mock calls are cheap and don't model physical contention) --
confirmed by reproducing it directly with `threading`, no real hardware
needed, once the shape of it was suspected.

**Old design:** `_read_worker`'s `while not self._read_stop.is_set():` loop
never stopped on its own. Selecting a tag from the list (`OK` →
`read_detail`) did **not** call `_stop_read()` -- the worker kept calling
`hal.nfc_scan()` in the background indefinitely. Pressing the manual
"Attack" button then started a *second* background thread
(`_classic_attack_worker`) calling `hal.nfc_mifare_classic_auth()` /
`read_block()` -- **while the first thread was still scanning**. Both
threads drove the same `RealNfcHAL` instance (SPI bus, chip registers, the
RF field on/off state) with no lock between them.

This matches the real-device symptom from 2026-11-30 far better than the
"GIL/CPU contention with the render loop" theory tried at the time: an
isolated script competing with a real 30fps display-write thread showed no
meaningful slowdown, but two of this tool's *own* threads fighting over the
same chip's registers and FIFO -- one mid-exchange, the other resetting the
field for a fresh scan -- is a direct, unsynchronized conflict over the same
hardware state, consistent with the auth path intermittently failing and the
attack appearing to run for minutes without visible progress.

**New design removes the overlap structurally, not with a lock:**
`_read_worker` returns immediately after handing a found tag to
`_handle_found_tag` (which synchronously starts the attack thread *before*
the scanning thread's own function returns). There is no state where
`_read_worker`'s loop and `_classic_attack_worker` are both alive and both
touching the HAL: scanning stops *because* it already produced the one thing
it was looking for. `BACK` from `read_detail` or a finished/cancelled attack
calls `_start_read()` again, but only after the previous worker (read or
attack) has already finished -- never while one is still running.

Confirmed directly in a non-mock, `threading`-only test (no tool, no mock
HAL, just `_classic.run_dictionary_attack` in a background thread): a
`stop()` flag set externally is honored within the first key checked once no
other thread is contending for the same resources -- the dictionary-attack
code itself (`tools/nfc/_classic.py`) was never the problem; letting two
hardware-driving threads coexist was.

## Blank-screen bug also fixed here

A real device run hit an uncaught exception inside the attack worker thread
(see `tools/nfc/_classic.py`'s new per-key/per-block `try/except` added the
same day, in `docs/superpowers/specs/2026-11-30-mifare-classic-hw-findings.md`).
`_classic_attack_worker` had no `except` clause: `_classic_attack_result`
stayed `None` forever and `_classic_attack_running` flipped to `False` in
`finally`, which rendered as nothing but the header and an `"ESC Back"`
footer -- indistinguishable from a frozen tool. `_classic_attack_worker` now
catches and stores the exception in `_classic_attack_error`, and the render
code shows it with a `Retry` action instead of going blank.

## Test-writing note

While rewriting `tests/test_nfc_tool.py` for this flow, calling
`tool._handle_found_tag(...)` manually right after `tool.on_key(ctx, "OK")`
(to simulate discovery deterministically) raced the *real* `_read_worker`
thread that `on_key` had just started -- the mock HAL always has a tag ready,
so the real worker finds its own (different) tag and calls
`_handle_found_tag` again concurrently, re-clearing
`_classic_attack_stop` out from under a test that had just set it. Call
`tool._stop_read()` before any manual discovery simulation in a test.
