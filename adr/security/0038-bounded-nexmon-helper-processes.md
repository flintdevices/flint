# ADR-0038

Title: Bound child processes in the setuid Nexmon toggle helper
Status: Accepted
Category: Security
Tags: [nexmon, setuid, process-timeout, cyw43439]
Keywords: flint-nexmon-toggle, nexutil, waitpid, timeout, SDIO
Summary: Every `nexutil` action run by `flint-nexmon-toggle` has an internal
3-second deadline covering child exit and captured output. The helper
terminates the child process group and returns an action-specific error rather
than waiting indefinitely.
Related: ADR-0006 (setuid helper pattern), ADR-0033 (Nexmon firmware), ADR-0036
(radio/monitor invariant)
Date: 2026-12-13

---

## Context

`flint-nexmon-toggle` forks `nexutil` for status, monitor on/off, channel, and
RSSI/MAC reads. Its previous `waitpid(..., 0)` and blocking pipe reads had no
internal timeout. `RealSysHAL.exec` has a 10-second outer timeout, but that
does not guarantee that a forked helper child will close inherited capture
pipes or be reaped promptly.

The user reported intermittent helper timeouts. On the `cpz`, the timeout was
not reproduced during diagnosis. The installed binary did repeatedly fail
channel changes with `nexutil: Too many arguments` because it predated the
attached `-k<channel>/20` source fix. Current-source helper tests and a live
capture verified the corrected channel form; separate live commands completed
quickly. The unbounded child waits remain a confirmed reliability gap.

## Decision

- Use a 3-second monotonic deadline for every `nexutil` execution, including
  status output capture and exact-byte RSSI/MAC capture.
- Put each child in its own process group. On deadline, send SIGTERM, wait a
  short 100 ms grace period, then send SIGKILL.
- Make output reads nonblocking and poll the pipe and child status against the
  same deadline; do not call a blocking `read()` or blocking `waitpid()` after
  expiration.
- Return nonzero and print the action plus `timed out` so the HAL/tool error
  surface explains which operation failed.
- Keep argv-based `execv`, the fixed production `NEXUTIL` path, and the
  existing HAL 10-second timeout as an outer safeguard. A compile-time
  `NEXUTIL` override is permitted only for the test build.

The helper deadline bounds the parent helper's wait and prevents a user-facing
indefinite stall. It cannot recover an SDIO/driver operation stuck in an
uninterruptible kernel state; that may still require radio recovery or reboot.

## Consequences

- `status`, `on`, `off`, `channel`, and `rssi-mac` return a useful failure
  within a bounded interval when `nexutil` stalls.
- A child stuck in an uninterruptible kernel operation may outlive the helper
  after signals are sent; the error is surfaced but the hardware operation is
  not guaranteed to recover.
- Tests compile the helper against a fake `nexutil` to verify the attached
  chanspec argument and timeouts in normal, text-capture, and binary-capture
  paths.
- `make deploy` compiles this source on the target before setting the helper's
  installed root ownership/mode through `packaging/postinst`.
