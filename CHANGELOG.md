# Changelog

All notable changes to this project will be documented here.

Format: English only, grouped by tool/scope.
See [docs/releasing.md](docs/releasing.md) for how to generate entries.

---

## [0.0.7] - 2026-06-05

### core
- **New:** Add NavigationMixin and migrate all multi-view tools

### System
- **New:** Add support for arm64 architecture in packaging and build process
- **New:** Update on_key methods to return None for improved consistency across tools
- **New:** Update on_key methods to return string for BACK key handling across multiple tools
- **New:** Refactor display dimensions to use DISPLAY_WIDTH and DISPLAY_HEIGHT constants

---

## [0.0.6] - 2026-06-04

### capture-reel
- **New:** Add script to capture Instagram Reels via WebSocket and assemble with ffmpeg

### System
- **New:** Update on_key method to return string for BACK key handling across multiple tools

---

## [0.0.5] - 2026-06-04

### app-shell
- **Fixed:** Remove BACK key handling from AppShell and update tests for screen propagation

### cctv_scanner
- **Refactored:** Improve camera scanning logic and UI rendering

### core
- **New:** Add HwConfig persistence layer

### file-browser
- **Fixed:** Update key handling from KEY1 to KEY2 and adjust related tests

### file-manager
- **New:** Implement new folder creation functionality and update rendering

### hal
- **New:** Wire hw_config.json into HAL assembly
- **New:** Add IrPins, GpsPins; move GPS out of LoraPins
- **Fixed:** Pass gps_pins separately to RealLoraHAL

### hw-settings
- **Fixed:** Update theme imports and adjust font loading in HwSettingsBase
- **Fixed:** Ensure pin values do not go below zero and update key hints formatting
- **Fixed:** Resolve lint errors — unused imports, return types, missing category attr

### tools
- **New:** Add Settings tool for IR, GPS, LoRa, NFC, RF categories

### ui
- **New:** Add HwSettingsBase shared settings screen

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
