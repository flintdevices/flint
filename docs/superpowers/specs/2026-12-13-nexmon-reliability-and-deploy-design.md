# Nexmon reliability and deploy parity

Date: 2026-12-13
Status: approved for implementation

## Problem and evidence

The CardputerZero `cpz` has Nexmon firmware active, but the persisted
`/home/pi/.flint/prefs.json` currently selects `monitor_source: dongle`. The
device has no USB monitor-capable adapter. The Wi-Fi Settings source toggle
does persist correctly: an isolated on-device run saved `onboard`, then a new
`WifiManagerTool` instance loaded it. The real preference remains unchanged.

The installed `/usr/lib/flint/helpers/flint-nexmon-toggle` is stale relative
to the source. During a live Device Finder run, its `channel` action failed
15 times with `nexutil: Too many arguments`; `_iface.start_onboard_channel_hop`
swallowed each error, making the list look idle while hopping was broken.
Compiling the current C source into a temporary on-device binary fixed the
channel call. With that binary routed into a live Device Finder capture, 10
channel changes completed in 12 seconds, the tool found 13 networks, and no
timeout occurred. A separate UI-path run rendered the networks view and
accepted navigation.

The reported helper timeout was not reproduced: observed Nexmon commands
completed in at most 0.21 seconds. The helper does have unbounded `read()` and
`waitpid()` paths, so a blocked `nexutil` can keep the helper waiting. In
addition, `WifiManagerTool._probe_all()` queries Nexmon monitor status even
when the selected source is `dongle`.

## Goals

1. Make failures in Nexmon channel hopping visible instead of silently
   presenting a stale network list.
2. Bound helper execution so a blocked `nexutil` does not indefinitely block
   its parent helper.
3. Keep monitor-source selection manual and persistent; report a mismatch
   between the selected source and available hardware without silently
   changing the user's preference.
4. Make `make deploy` install the same runtime payload and apply the same
   `postinst` provisioning as the arm64 `.deb`, without generating a `.deb`.
5. After verification, commit on `develop`, push it, and deploy to `cpz`.
6. Make Flint launched by APPLaunch render into the framebuffer surface that
   the launcher leaves available for its external app.
7. Preserve the existing `make deploy-fast` source-only workflow.

## Decisions

### Monitor source is explicit user intent

`Prefs.monitor_source` remains either `dongle` or `onboard`. Installing or
activating Nexmon does not automatically change it: a USB dongle and the
onboard radio can coexist, and the onboard path has different capabilities.
Deployment preserves the user's value; `cpz` is configured as `onboard` for
the follow-up hardware validation.

When a `MonitorSourceGate` blocks because the selected dongle is absent but
Nexmon firmware is active, its guidance will say which source is selected and
where to switch to Onboard in Wi-Fi Settings. `DeviceFinder`'s UI worker will
perform the same source-readiness preflight as its CLI path and will not
fallback to treating `wlan0` as a dongle. `WifiManagerTool` will query
`wifi_nexmon_active()` only when the selected source is onboard and the radio
is enabled.

### Channel-hop errors are surfaced

Onboard channel changes must not run concurrently with a beacon capture.
`run_onboard_channel_sweep` will set one channel, capture beacons for a
bounded 2-second window, wait 3 seconds after capture ends, then advance to the
next channel. The settle always completes on stop as well, so monitor mode is
not disabled until at least 3 seconds after the final capture window. The
three-channel cycle is approximately 15 seconds. The HAL
beacon-sniff operation accepts an optional timeout so quiet channels cannot
leave a window open indefinitely. `device_finder`, `beacon_monitor`, and
`evil_twin_detect` use the same sweep and surface channel-setting failures
through their existing error state.

This replaces continuous 1 Hz hopping. On 2026-12-13 hardware testing, a
rendering Device Finder reproduction made 185 successful channel changes;
the 186th helper call, for channel 11, timed out after about 3 seconds. The
kernel logged `brcmf_proto_bcdc_msg failed w/status -110` during that call. No
RSSI poll or concurrent Nexmon helper call was active. Three earlier
90-second CLI scans had passed, confirming the failure is intermittent rather
than ruled out by short clean runs. The toggle helper already documents that
a chanspec change within about 3 seconds of a capture ending can wedge SDIO.
Windowed capture avoids changing channel during capture and observes that
settling interval before the next change.

### Nexmon child operations have a bounded deadline

The C toggle helper will apply a short internal deadline (3 seconds) to
`nexutil` execution, captured output, binary output, and child reaping. On
expiry it will terminate the child/process group, return a nonzero status, and
print an action-specific timeout message. The existing HAL-level 10-second
timeout remains an outer safeguard. This bounds the helper's wait; it does
not promise recovery of a kernel operation that is itself uninterruptible.

The current channel argument format (`-k<channel>/20`) remains the supported
format and will be regression-tested against a fake `nexutil` executable.

### APPLaunch uses the framebuffer backend

The installed `/usr/bin/flint` wrapper will set
`FLINT_DISPLAY_BACKEND=framebuffer` unless the caller explicitly overrides
it. `flint.display.factory` will accept `auto`, `framebuffer`, or `wayland`.
Direct `python -m flint` / `make run-real` keeps `auto` detection, so a
Wayland development session still selects `WaylandSDLDisplay`.

After the manual deploy, APPLaunch showed its loading screen while the child
Flint process remained alive. The child inherited `WAYLAND_DISPLAY=wayland-0`
and loaded the Wayland/DRM path. With Wayland disabled, the same source
rendered Flint's splash to the 320×170 panel framebuffer. This is an
APPLaunch-specific backend choice; it does not change the direct development
backend.

### `make deploy` mirrors the installed arm64 payload and `postinst`

For an already provisioned CardputerZero, `make deploy HOST=...` will:

1. Stage the source, runtime resources, wrapper, APPLaunch entry/icon,
   CodeGotchi hook, `packaging/postinst`, and pinned Nexmon assets.
2. Stop APPLaunch only if it is active and register its restart trap before
   the stop attempt; a stop failure aborts deployment.
3. Copy the user-writable `/tmp/flint_sync` into a root-owned, read-only
   snapshot under `/var/tmp`; root consumes only that snapshot, not mutable
   staging files.
4. Sync the runtime tree into `/opt/flint` and package-owned runtime files to
   their `.deb` paths. Compile every helper from `packaging/helpers/*.c` on the target with its
   native `cc -static`, then install the binaries under
   `/usr/lib/flint/helpers`.
5. Run the same `packaging/postinst` source used by the `.deb`.
6. Remove stale setuptools build metadata and force-reinstall the current
   `/opt/flint` source into the existing virtualenv (preserving the current
   `make deploy` same-version update behavior).
7. Clean the staging directory and restart APPLaunch.

The deploy target will check that the target compiler and pre-existing `.deb`
runtime dependencies are available; it will not run `apt update` or install
dependencies on every source deployment. It will not generate a `.deb`.
`make deploy-fast` remains a separate source-only target that does not rebuild
helpers or run `postinst`.
Reusing `packaging/postinst` avoids a second, drifting implementation of
permissions, services, capability bits, and firmware backup setup.

## Error behavior

- A source mismatch is displayed with an explicit instruction; the tool does
  not mutate `monitor_source`.
- A failed channel change stops the sweep and is shown by the consuming tool,
  rather than retrying silently forever.
- A blocked `nexutil` action returns a helper error within the helper deadline
  when the child can be signaled; the HAL/tool displays the returned error.
- A deploy failure restarts APPLaunch via the registered trap and reports the
  failing stage. It does not claim success if helper compilation, installation,
  or `postinst` fails.

## Testing and verification

- Add tests for source mismatch guidance, Device Finder readiness preflight,
  Wi-Fi Settings avoiding an unnecessary Nexmon status call in dongle mode,
  and hopper failure reporting in each consumer.
- Compile the C helper in a test using a fake `nexutil`; verify the attached
  channel argument and bounded timeout behavior for a blocking fake child.
- Test that each onboard channel change occurs between bounded beacon-capture
  windows, that the 3-second settle is interruptible, and that failures stop
  the sweep and reach each consumer.
- Exercise deploy staging/commands with a dry run or targeted Makefile checks.
- Run `make lint` and `make test`.
- On `cpz`, run `make deploy HOST=pi@cpz`, verify the installed helper matches
  the current build, and run Device Finder with the persisted `onboard`
  preference. Launch Flint from APPLaunch and confirm its UI appears on the
  320×170 panel and returns to APPLaunch when closed. Preserve the preference.
- Commit the verified changes on `develop`, push to `origin`, and deploy that
  pushed revision to `cpz`.

## Directly and indirectly affected tools

- **Directly:** `tools/wifi/device_finder.py`,
  `tools/wifi/beacon_monitor.py`, `tools/wifi/evil_twin_detect.py`, and
  `tools/wifi/wifi_manager.py`.
- **Indirectly:** `tools/wifi/nexmon_monitor.py` and monitor-source consumers
  of `tools/wifi/_iface.py`, including `human_detector.py`, `mac_tracker.py`,
  `multissid_tracker.py`, `packet_monitor.py`, `pwnagotchi.py`, and
  `probe_scan.py`. The shared helper is also used by other `enter_monitor_mode`
  consumers when `monitor_source` is `onboard`.

The implementation adds ADR entries for bounded helper behavior, deploy parity,
APPLaunch framebuffer selection, and windowed Nexmon channel scanning.

## Follow-up hardware result — 2026-12-13

The windowed implementation was deployed to `cpz` and exercised through the
framebuffer-rendering Device Finder path for 10 minutes. It completed 116
channel changes with no helper failures and no kernel `-110` events; the
slowest channel helper call was 0.07 seconds. The scan ended without a tool
error, found 14 networks, exited monitor mode successfully, and wlan0
reconnected to `Casita`. Beacon Monitor and Evil Twin Detect each ran for 30
seconds on onboard mode with no errors; kernel `-110` remained at zero and the
Nexmon status helper returned `0` with the monitor toggle off afterward.
