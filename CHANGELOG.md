# Changelog

All notable changes to this project will be documented here.

Format: English only, grouped by tool/scope.
See [docs/releasing.md](docs/releasing.md) for how to generate entries.

---

## [0.0.4] - 2026-06-03

### file-manager
- **Fixed:** Correct key bindings for file operations

---

## [0.0.3] - 2026-06-03

### file-manager
- **New:** Implement ACTION_MENU state with action list overlay
- **New:** Implement RENAME state with StringEditor
- **New:** Implement DELETE state with Modal confirmation
- **New:** Implement MOVE state with dir picker
- **New:** Implement DETAILS state with MD5 and file metadata
- **New:** Implement EDITOR state with line editing and save
- **Docs:** Add design spec for file manager tool
- **Docs:** Add implementation plan

### input
- **New:** Add LONG_OK long-press support to evdev input
- **New:** Add LONG_OK long-press support to pygame keyboard input

### rf
- **New:** Port NRF24 MouseJack from Bruce

### ui
- **New:** Extend FileBrowserScreen with focused_entry and ACTION signal

### wifi
- **New:** Port WPS Pixie Dust attack tool from Raspyjack

### System
- **New:** Add FileManagerTool skeleton with BROWSE state

---

## [0.0.2] - 2026-06-03

### categories
- **New:** GPS and LoRa category icons added to the main menu

### changelog
- **New:** CI script for changelog extraction from CHANGELOG.md
- **New:** `make changelog` target for automated release notes generation
- **New:** Automatic injection of release notes body into GitHub Release
- **New:** `/changelog` skill for Claude Code

### core
- **New:** `nav` field added to `FlintContext` and wired into the shell

### gps
- **New:** GPS Info tool with initialization, rendering, and GPS location polling

### input
- **New:** F1–F5 keys mapped to KEY1–KEY5 in the pygame input backend

### js_runner
- **Refactored:** Replaced hand-rolled list view with the reusable `FileBrowserScreen`

### lora
- **New:** LoRa Radio tool ported from Bruce — SX1262 HAL + FlintTool
- **Fixed:** LoraRadioTool icon corrected to `None`

### mock
- **New:** `MockSysHAL` intercepts offensive binaries to enable RUNNING-state screenshot capture

### nfc
- **New:** NFC capabilities and scanning functionality implemented

### rf
- **New:** RF Scan & Copy ported from Bruce — CC1101 HAL + FlintTool
- **New:** CC1101 HAL implementation enhanced with scanning functionality

### screenshots
- **New:** Headless screenshot capture script with metadata
- **New:** SHOTS list overhauled — 9 high-impact captures including 4 attack-in-progress shots

### ui
- **New:** `FileBrowserScreen` implemented — skeleton, entry loading, navigation, rendering, and export from screens package
- **New:** Shell tool implementation documentation added and `FileBrowserScreen` enhanced

### System
- **New:** `run-no-mock` Makefile target added for non-mocked execution
- **New:** Shell tool configurations and parameters enhanced; shell tools regenerated
- **New:** Traceroute tool configuration and parameters updated for improved usability
- **Refactored:** Header drawing standardized across all tools; channel hopping functionality introduced
- **Refactored:** Wi-Fi tools and parameters refactored for improved consistency and usability

---
