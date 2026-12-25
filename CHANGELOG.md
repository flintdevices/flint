# Changelog

All notable changes to this project are documented here, written for the people who use flint.

See [docs/releasing.md](docs/releasing.md) for how to generate entries.

---

## [0.0.84] - 2026-12-25

### Wi-Fi
- **Fixed:** Device Finder now stays locked on your selected network, even when new networks are discovered during scanning
- **Improved:** Hunt mode is more reliable — requires multiple strong readings before declaring FOUND, and includes a Mute button (KEY2) to toggle audio

---

## [0.0.83] - 2026-12-25

### Wi-Fi
- **Fixed:** Device Finder now displays stable signal readings with continuous beeping and keeps the selected network selected when new networks appear
- **Fixed:** Captive portal tools (Evil Portal, Evil Twin, Karma) now properly initialize with correct privilege escalation and port 80 binding
- **Fixed:** Wi-Fi capture tools no longer hang on exit (Device Finder, Station Scan, Handshake Capture)
- **Fixed:** Human Detector no longer shows an inaccurate compass bearing

---

## [0.0.82] - 2026-12-24

### Wi-Fi
- **Fixed:** Wi-Fi attack and monitoring tools now reliably enter monitor mode and clean up properly when exiting

---

## [0.0.81] - 2026-12-16

### Internationalization
- **New:** Full language support — select Portuguese (Brazil), Simplified Chinese, or Korean from Settings to translate the entire interface and all tools
- **Improved:** Chinese and Korean characters now render correctly with optimized font loading instead of showing placeholder boxes and slow renders on first use
- **Fixed:** String extraction for translations now works correctly across Python versions, maintaining catalog accuracy

### Wi-Fi
- **Fixed:** WPA crack status now displays in all languages

---

## [0.0.80] - 2026-12-15

### BadKB
- **Fixed:** BadKB no longer disables Android Debug Bridge (ADB) when not active — USB HID gadget now binds only when the tool is open

### Wi-Fi
- **Fixed:** Device Finder and beacon monitoring no longer wedge — the firmware issue was permanently fixed upstream, and temporary workarounds have been removed

---

## [0.0.79] - 2026-12-13

### Wi-Fi
- **Fixed:** Nexmon channel hop
- **Improved:** Wi-Fi settings hub with Nexmon

---

## [0.0.78] - 2026-12-12

### Wi-Fi
- **New:** Consolidated Wi-Fi management hub that combines settings, monitor mode, and firmware updates in one place
- **Improved:** Firmware activation now shows a pending reboot state for clearer user feedback

---

## [0.0.77] - 2026-12-12

### Wi-Fi
- **Fixed:** Onboard Wi-Fi scanning (Device Finder, Beacon Monitor, and similar tools) now works reliably in installed packages

---

## [0.0.76] - 2026-12-12

### File Manager
- **Improved:** File Manager now includes Loot Browser functionality with a quick shortcut to the captures folder and smart details for wireless captures (SSIDs, packet counts, capture type)

### Hardware
- **Fixed:** MouseJack now correctly reports nRF24 hardware as unavailable instead of showing fake scan results

### RF
- **Improved:** RF Spectrum tool now covers the full CC1101 frequency range (300-440 MHz and 779-928 MHz) with a band-switch button

### Wi-Fi
- **New:** Device Finder discovers nearby wireless networks with live signal strength tracking
- **Improved:** Onboard Wi-Fi scanning tools now feature fast automatic channel hopping and correct detection of hardware-specific limitations

---

## [0.0.75] - 2026-12-11

### Input
- **Improved:** Keyboard detection now works reliably under Gh0st OS and other sandboxed launcher environments, with better error reporting for missing or unavailable keyboard devices

### Sub-GHz

#### RF Hardware
- **New:** Support for FSK modulation on the onboard CC1101 chip (FM238/FM476 automotive frequencies), validated on real hardware

#### RF Protocols — Rolling Codes
- **New:** Support for 28+ automotive rolling-code protocols: Chrysler V0, Ford V0/V1/V2/V3, Honda V0/V1/V2, Kia V0/V1/V2/V3/V4/V5/V6/V7, Mazda V0, Subaru PPM, StarLine (KeeLoq), Peugeot/Citroën PSA (Mode 0x23/0x36), Fiat V0/V1/V2, Renault V0/V1, VAG (Type 2/AES-128), and Scher-Khan PWM. Covers both cleartext and encrypted codes from real vehicles

#### Sub-GHz Tools — Phase 1
- **New:** Frequency hopping scanner that cycles through ISM bands when no signal is found, with manual toggle control
- **New:** PSA bruteforce tool with hex key entry and progress tracking to recover keys from captured signals
- **New:** Timing Tuner debugging tool to compare captured signal pulse timings against protocol specifications
- **Improved:** Saved Decode now correctly handles rolling-code captures instead of corrupting them, and displays recognized protocol name, serial, and counter

---

## [0.0.74] - 2026-12-09

### Interface
- **Improved:** Splash screen now features an animated mascot introduction, and the home screen displays the version number

---

## [0.0.73] - 2026-12-08

### Wi-Fi

- **New:** Native Wi-Fi packet sniffer using the onboard CYW43439 chip—capture packets in real time without a USB dongle
- **Improved:** Packet capture and monitoring tools can now run on the onboard Wi-Fi chip instead of requiring a USB dongle, selectable from Wi-Fi Settings > Monitor Setup

---

## [0.0.72] - 2026-12-08

### BadKB
- **New:** BadKB tool for executing USB HID keyboard payloads via USB, with community library support (UberGuidoZ), customizable gadget settings (keyboard layout, manufacturer, product, VID/PID), and automatic USB suspend recovery

---

## [0.0.71] - 2026-12-06

### Wi-Fi
- **Fixed:** Wi-Fi monitor mode now correctly selects the monitor-capable adapter when multiple Wi-Fi interfaces are present (fixes issue #293)

---

## [0.0.70] - 2026-12-05

### General
- **Fixed:** Resolved multiple hardware integration issues with Cap-LoRa-1262 including power management, GPIO handling, GPS UART configuration, and SX1262 chip initialization

### IR
- **Fixed:** IR database repository reference corrected

---

## [0.0.69] - 2026-12-03

### Hardware Config
- **New:** Hardware slots now automatically configure sensible defaults based on your board profile, with support for RF, NFC, LoRa, and GPS options

### IR Remote
- **Improved:** IR remote control now properly handles pause and resume keys

### Sound
- **New:** Sound notification feedback for events

---

## [0.0.67] - 2026-12-03

### NFC
- **New:** MIFARE Classic card emulation with AUTH and READ support
- **Improved:** Real-hardware diagnostics for MIFARE Classic emulation troubleshooting

### Preferences
- **New:** Configurable beep preference to control audio feedback for tag detection and signal capture

### RF
- **Fixed:** MouseJack now properly handles all keys after injection (previously ESC and other keys were swallowed)
- **Improved:** MouseJack target selection now has visual highlighting for clarity
- **Improved:** RF Signal Generator — TAB switches between frequency and key fields, UP/DOWN adjusts values
- **Improved:** Sub-GHz, Wardriving, and MouseJack signal capture now provide audio feedback on detection
- **New:** Support for 5 additional Sub-GHz protocols: Dooya, Clemsa, SMC5326, Hormann HSM, and Intertechno_V3

### Sound
- **Fixed:** Audio output issues addressed with silent lead-in for tone playback

---

## [0.0.66] - 2026-12-02

### Audio
- **Fixed:** Beeps now play completely instead of being truncated

### NFC
- **Improved:** Emulation now works with more devices (Flipper Zero, Proxmark3) through better protocol support, automatic status detection, and reliability diagnostics
- **Fixed:** Write operations can be cancelled with BACK instead of waiting for them to complete
- **Improved:** NFC screens display card status prominently and detect tags immediately with optimized performance

### UI
- **Fixed:** File rendering with better error messages and layout adjustments
- **Improved:** Overall responsiveness through performance optimizations

---

## [0.0.65] - 2026-12-02

### Hardware & Devices
- **Improved:** CC1101 power management during NFC emulation for more reliable tag reading and writing

### Interface
- **New:** Physical key numbers (4–8) now appear in each action bar slot so you know exactly which key to press — no more guessing from the label position
- **New:** Battery status indicator in the status bar shows when the device is charging
- **Fixed:** Badges and information displays in RF, IR, Bluetooth, Wi-Fi and system monitor tools no longer get cut off by the status bar — over 10 visual clipping bugs fixed

### NFC
- **New:** MIFARE Classic key dictionary attack — when you read a Classic card, flint automatically tries 2,475 real-world default keys (plus any you've added) and cracks the sectors in real time, displaying progress and cracked keys live
- **New:** Dictionary attack results are written to .nfc files as real block data instead of placeholders, so cracked sectors are saved with their actual contents
- **New:** Auto-start attack flow (Flipper-style) — touch a MIFARE Classic card and the attack begins immediately with a "don't move it" message; any other tag type goes straight to details
- **Improved:** NFC emulation now supports NTAG213 emulation, includes diagnostics for PT_Memory readback to verify data integrity, and handles GET_VERSION commands
- **Improved:** Tags now emit an audio beep when detected, providing immediate feedback even if you're looking away

### Sound
- **New:** Sound functionality integrated into the hardware abstraction layer — tools can now trigger beeps and audio alerts

### Deployment
- **Improved:** Installation now enforces a full pip reinstall and cleanup to prevent stale site-packages from masking updated tools

---

## [0.0.64] - 2026-11-30

### Bluetooth
- **Fixed:** FindMy Beacon no longer shows "active" while nothing is being transmitted — Bluetooth errors are now reported, and the Bluetooth radio is unblocked on install and at every boot
- **New:** FindMy Beacon has Start/Stop on key 4 and "New ID" on key 5 to broadcast as a new device

### Interface
- **New:** Tool actions now live on the number keys 4–8 right under the screen, each labelled directly above its key — no more holding fn for F1–F4
- **New:** Press h for help in any tool; an "h:help" marker in the status bar shows when help is available
- **Improved:** Every screen now shows all its actions over keys 4–8 — Sub-GHz, NFC, Wi-Fi, CCTV, Monitor Mode and every command form (Run or Save on key 4 from any field), while TAB only moves between fields
- **Fixed:** Typing names in Sub-GHz, IR and NFC no longer turns letters or digits into shortcuts, deleting saved NFC tags asks for confirmation first, and YES/NO buttons in dialogs are no longer cut off

### Web
- **Improved:** The web remote has buttons for keys 4–8 and help, and digits can now be typed into fields from the browser

---

## [0.0.63] - 2026-11-29

### IR
- **Improved:** IR Remote screens now fit properly with next-step guidance always visible, a scrollbar on long lists, and clearer errors when a code fails to send

### Interface
- **Fixed:** Cleaned up inconsistent naming across RF/NFC menus (Sub-GHz hyphenation, and the NFC tool renamed to "Tags" to stop it colliding with its own category)

### NFC
- **New:** New unified NFC tool (Home → Read/Saved/Write): read tags with a live listening indicator, browse and manage a Saved library of .nfc files, and write URL/Text/Wi-Fi/vCard/phone records with per-page progress
- **New:** Read and write NFC tags from the command line via flint-cli
- **Fixed:** Write's field editor now actually works — previously it wrote a placeholder value instead of what you entered
- **Improved:** Saved and Read lists now scroll to follow your selection, Delete works with either footer key, unreadable files show a clear message, and EMV card reads are saved in the same .nfc format as other tags

### RF
- **New:** New Sub-GHz tool (replacing RF Listen): read and decode signals with history, record raw captures with REC/STOP and a live waveform, and browse, send, rename or delete saved .sub files
- **New:** Download a community Sub-GHz signal database directly from Saved
- **New:** Broader protocol support for reading and sending Sub-GHz signals (CAME, Nice FLO, Holtek, GateTX, Linear, Cham_Code, alongside the existing Princeton/EV1527)
- **Fixed:** Sub-GHz screens now fit the display correctly, and the Delete hint no longer appears on downloaded read-only files

### Web
- **New:** The Web Server tool's port is now configurable in the app and persists across restarts

---

## [0.0.62] - 2026-11-28

### Interface
- **Fixed:** BACK key now navigates back one step within multi-screen tools instead of exiting, with proper handling of ongoing operations

### IR
- **New:** IR Remote tool with three sending modes: brute-force universal remotes across 9 device categories, pre-saved .ir remotes with in-app Flipper-IRDB download, and learning new remotes from real devices
- **Improved:** Rich visual guidance in IR tools with step tracking, activity indicators, and device previews

### NFC
- **Improved:** NFC tools now feature visual guides with step tracking, card graphics, live activity feedback, and error tips

### RF
- **Fixed:** RF signal detection now correctly identifies active signals across all frequency bands
- **Fixed:** CC1101 radio transmission and reception now work properly with correct timing, calibration, and antenna control
- **Improved:** Visual guides for RF tools with live waveform display, signal strength meters, frequency information, and step-by-step instructions

### Status
- **New:** Battery percentage display option in the status bar with improved retrieval and error handling

---

## [0.0.61] - 2026-11-26

### Infrared
- **Fixed:** TV-B-Gone now actually transmits on the device instead of failing with "Bad address" — every built-in code, including the long ones, goes out
- **New:** About 90 TV codes that were silently skipped (Panasonic, RCA, Pioneer and newer NEC and Sony variants) are now included
- **Fixed:** Sony and Philips-style codes are now sent with the correct signal, so they can be recognised by the TV
- **Improved:** A code that fails to send is skipped and counted instead of stopping the whole run, errors show the real reason, and cancelling then restarting no longer sends two overlapping runs

### Wi-Fi
- **Fixed:** Beacon and Pwnagotchi sniffing now show a clear error when a required component is missing, instead of silently doing nothing
- **Fixed:** Evil Twin no longer disappears from the tool list when one of its template files is missing

### General
- **Fixed:** Long-running tools and the web interface no longer slowly use up memory on the device

---

## [0.0.60] - 2026-11-25

### Network
- **Fixed:** CCTV Scanner now actually scans the network from the command line instead of silently returning nothing

### NFC
- **Fixed:** Reading an EMV bank card no longer fails on cards (common with Visa) that require transaction qualifiers before starting
- **Fixed:** Reading larger NFC/EMV card responses that arrive in multiple chunks no longer times out partway through

### RF
- **Fixed:** RF Scan can now actually detect a live signal — it previously went deaf within a fraction of a second of starting to listen on a frequency

### Wi-Fi
- **Fixed:** Monitor mode now works reliably across all Wi-Fi attack and capture tools, instead of silently failing depending on what else was installed
- **Fixed:** Beacon Spam now shows the real error when it fails to start, and properly stops and cleans up when you exit the tool

---

## [0.0.59] - 2026-11-01

### Store
- **Fixed:** App store metadata now uses the correct schema for CardputerZero store publication

---

## [0.0.58] - 2026-11-01

### RF Tools
- **New:** RF Spectrum Analyzer, Passive Listener, Signal Generator, and Brute-Force transmitter for comprehensive SubGHz exploration and testing
- **Fixed:** RF Scan now properly sweeps curated ISM frequency bands instead of checking a single fixed point

### NFC
- **New:** EMV contactless card reader for reading bank card data (PAN, expiry, cardholder name), APDU shell for manual ISO-7816 command exploration, and NDEF tag writer for programming Type 2 tags with URLs, text, Wi-Fi credentials, and vCards
- **Fixed:** NFC tag detection now correctly identifies all ISO-DEP tag families, and ISO-DEP/APDU sessions are more robust to communication failures

### Build
- **Fixed:** CI build no longer fails due to renamed AppBuilder repository

---

## [0.0.57] - 2026-09-26

### Interface
- **Improved:** Interface text now meets AppStore readability standards with larger fonts (minimum 12px) and proper spacing — fixes text overlap, badge clipping, and column alignment issues across all tools
- **Fixed:** Terminal tool output now displays correctly without font ligatures that were distorting fixed-width columns

---

## [0.0.56] - 2026-09-25

### NFC
- **New:** NFC Scan now listens continuously: hold a tag to the reader and it is added to the table, with no button press needed
- **New:** Select a tag with ▲▼ and press OK to open its details: chip model (NTAG213/215/216, Ultralight EV1), NDEF content including links, text, Smart Posters and Wi-Fi credentials, and the raw data, updating live while the tag stays in range
- **New:** Save a tag from its details screen as a JSON file in ~/flint/loot/NFC
- **Fixed:** NFC Scan found no tags on every attempt after the first
- **Fixed:** NFC now works after a reboot with no manual setup, without running flint as root
- **Fixed:** When the NFC reader cannot start, the screen now says why instead of staying empty or showing a generic message
- **Fixed:** flint-cli nfc_scan no longer fails on tags that contain NDEF data

---

## [0.0.55] - 2026-09-25

### NFC
- **New:** NFC tag scanning now works with support for reading NDEF content from Type 2 tags

### RF
- **Fixed:** RF receiver no longer generates false triggers from ambient noise

### Interface
- **Fixed:** Crash when opening hardware settings on CardputerZero

### WiFi
- **Improved:** Monitor mode detection now consistent across WiFi tools

---

## [0.0.54] - 2026-09-24

### Packaging
- **Fixed:** Device package installation now completes reliably and quickly instead of timing out or crashing
- **Known regression:** The JavaScript runner tool is temporarily unavailable on-device (its engine had no prebuilt ARM64 package and compiling it on-device broke installation); tracked for a fix in issue #203

---

## [0.0.53] - 2026-09-05

### Packaging
- **Fixed:** Debian package now passes the AppStore maintainer-script scanner

---

## [0.0.52] - 2026-09-05

### Packaging
- **Breaking:** AppStore compliance required removing sudoers privileges; nexmon installation/activation and Evil Portal's network management features are temporarily unavailable on real hardware pending a setuid-helper replacement

---

## [0.0.51] - 2026-09-05

### Packaging
- **Fixed:** Flint now complies with CardputerZero AppStore requirements for correct install paths and package validation

---

## [0.0.47] - 2026-09-05

### HAL
- **Improved:** Hardware abstraction layer now provides standardized SPI and GPIO port interfaces for peripherals like E-ink displays and NFC modules, with real and mock implementations for all boards
- **Fixed:** Thread safety issue in CPU and network resource state tracking that could cause race conditions under concurrent access

### Beacon
- **Improved:** Simplified FindMy beacon management for more reliable operation

---

## [0.0.46] - 2026-07-10

### CLI
- **New:** CLI access to all offensive tools (Wi-Fi attacks, Bluetooth, RF, LoRa, NFC, IR, DNS spoofing, and more) with the exact same start/stop behavior as on-device
- **Improved:** Shell tools (nmap, dig, ping) are now hidden by default in flint-cli — use `--shell` to include them
- **Fixed:** Packaging bug that broke the flint-cli wrapper on every dpkg upgrade
- **Improved:** New `make sync-live` command for quick-iteration testing on already-installed devices without rebuilding the .deb package

---

## [0.0.45] - 2026-07-08

### CLI
- **New:** Console client (`flint-cli`) for running tools, fetching schemas, and authenticating to a running flint server
- **Fixed:** CLI authentication now properly discovers the auth API port, and handles event loop blocking, boolean flag defaults, and exit code reporting correctly

### Web
- **Improved:** Browser screencast now renders at the client-requested resolution for sharper text and better visual clarity
- **Fixed:** CLI API routes gracefully handle configurations without hardware access

### Wi-Fi
- **Fixed:** Evil Portal (AP mode) now reliably starts and stops without leaving orphaned processes or network hangs — includes improved permission handling for unprivileged execution, process exit confirmation, and NetworkManager coordination
- **Fixed:** Nexmon monitor mode now works reliably when running as an unprivileged user

---

## [0.0.44] - 2026-07-05

### Board & Devices
- **Fixed:** Display height correctly configured for Raspberry Pi 3B

### Nexmon
- **New:** Firmware activation and restore functionality for managing nexmon state

### Wi-Fi
- **Fixed:** Wi-Fi scanning and monitor mode now work reliably by requiring the iw package and improving nexmon installation detection

---

## [0.0.41] - 2026-06-27

### Display

- **New:** E-ink display support for Waveshare 2.13" V4 module on Raspberry Pi 3B+ with automatic frame rate optimization to match e-ink refresh capabilities
- **New:** Hardware-agnostic display configuration through device capability profiles supporting multiple resolutions, pixel formats (RGB565, MONO1BIT, GREY4BIT), and custom refresh intervals

### HAL

- **New:** Monitor mode and CSI (Channel State Information) capture via nexmon DKMS on supported boards with USB dongle fallback (MT7612U / AR9271)
- **Improved:** Wi-Fi status reporting now includes channel and RSSI information; better compatibility with older nmcli versions on Raspberry Pi OS
- **Fixed:** nexmon DKMS installation detection and monitor mode toggle on Raspberry Pi 3B+ with kernel 6.18+; monitor-mode radio state detection via iw link parsing

### Input

- **New:** Physical keyboard input support via USB and web server for devices without built-in keyboards (M5Stack Cardputer alternative input)

### Tools

- **New:** Monitor mode availability checks for 14 tools that require monitor-mode Wi-Fi capture (wiki sniffer, beacon monitor, deauth, etc.)
- **New:** Incompatibility screen utility for tools that depend on monitor mode when it's not available on the current hardware

### Wi-Fi Manager

- **New:** Integrated nexmon installation directly from the Monitor Setup view when monitor mode is not yet installed
- **Improved:** Monitor Setup view refactored with real-time nexmon installation status, live firmware swap feedback, and clearer device/kernel support table
- **Improved:** AP table navigation with scroll clamping and real-time monitor mode state detection across view transitions
- **Fixed:** AP table rendering consistency and wired connection filtering in managed mode status

### Packaging

- **New:** nexmon installation and firmware swap helpers bundled in the .deb package with sudoers NOPASSWD configuration for safe in-app installation

### Development

- **Fixed:** Development environment setup (`make run-dev`) now has feature parity with .deb installation for Wi-Fi tools and setcap capabilities

---

## [0.0.39] - 2026-06-23

### Gotchi
- **New:** Hacker Spirit pet character with enhanced animations and notifications

### Tools
- **New:** HumanDetector — detects human presence via Wi-Fi RSSI variance with real-time motion visualization and optional PPI radar mode (TAB toggle)
- **New:** PayloadGenerator — pure Python reverse/bind shell generator with integrated HTTP file server and TCP listener for catching shells

### User Interface
- **New:** Universal F1 help system — every tool now has contextual help accessible via F1 with scrollable content
- **New:** Animated Flint logo on splash screen

### Wi-Fi
- **Fixed:** Wi-Fi tools now consistently select the correct network interface, preventing accidental use of eth0 instead of wlan* adapters

---

## [0.0.38] - 2026-06-21

### Web
- **Improved:** High-resolution screen display and more reliable WebSocket reconnection

---

## [0.0.35] - 2026-06-21

### Capture Reel
- **New:** WebSocket authentication with token management

### Packaging
- **Fixed:** Multiple installation defects including missing pixie module, incomplete runtime dependencies, and missing cleanup on uninstall

---

## [0.0.34] - 2026-06-21

### CodeGotchi
- **New:** Sessions screen displays all active connections with per-row actions and improved connection tracking

### File Manager
- **New:** File browser redesigned with split-panel layout showing detailed file information (type, size, extension) on the right side

### Interface
- **New:** ToggleSwitch widget for boolean form fields
- **New:** ContextMenu widget for inline action menus
- **Improved:** Virtual keyboard now shows context breadcrumb and highlights focused keys and input borders with LED glow
- **Fixed:** All tools now use design system theme tokens and consistent F1-F4 key hints
- **Improved:** Added rounded rectangle drawing and form radius token for consistent styling

### General
- **Improved:** Enhanced notifications and context handling across components

---

## [0.0.33] - 2026-06-20

### Home
- **New:** Home screen with clock, mascot, system notifications, and customizable D-pad shortcuts. Press and hold BACK for 1 second to exit.

### Settings
- **New:** Customize D-pad shortcuts in Settings, and choose whether to display the home screen on startup.

### System Monitor
- **New:** Dashboard now displays battery percentage, voltage, and charging status. SD card storage usage shown with pie charts. Enhanced 3-column layout with CPU and memory history visualization.

---

## [0.0.32] - 2026-06-20

### Key Hints
- **Improved:** Key hint labels now display with proper vertical alignment

---

## [0.0.31] - 2026-06-20

### Fonts
- **Improved:** Font rendering upgraded to JetBrains Mono for clearer, crisper text display

### Interface
- **New:** Interface redesigned with visual depth (shadows and elevated elements), virtual keyboard for d-pad text entry, and enhanced components (detail screens, enriched forms, list items with sublabels and badges, breadcrumb navigation, and status indicators)
- **Improved:** Modal dialogs now support theme-aware styling

### Settings
- **Improved:** Theme and menu mode now cycle inline without opening the settings menu

---

## [0.0.30] - 2026-06-18

### General
- **New:** Debian packages now include CodeGotchi integration for package metrics and monitoring

---

## [0.0.28] - 2026-06-18

### CodeGotchi
- **New:** Interactive virtual pet tool with evolution states, animated sprites, and persistent stats. Install via the web interface and manage approvals from other tools through an overlay screen

### Hardware
- **New:** Backlight brightness control
- **Improved:** Corrected GPIO pinmap for Cap-Bus radio modules (CC1101, LoRa SX1262, NFC)

### Networking
- **Improved:** AP and NAT tools now use safer capability-based privilege wrappers

---

## [0.0.27] - 2026-06-16

### HAL
- **Fixed:** Device compatibility improved—hardware layer now gracefully handles boards with missing peripheral configurations instead of cryptic errors
- **Improved:** Monitor mode error messages are now clear and helpful

### Interface
- **New:** WarningScreen widget for displaying authorization prompts consistently across tools

### Wi-Fi
- **Fixed:** Wi-Fi scanning, monitoring, WPA cracking, and handshake capture tools now render correctly with improved thread safety
- **Fixed:** Monitor mode is now properly enabled in scanning tools and continuous attacks execute reliably

---

## [0.0.26] - 2026-06-15

### Evil Portal
- **Improved:** Evil Portal now runs as a persistent background service and continues operating after you exit the tool screen

### Interface
- **Improved:** Enhanced screen responsiveness, HiDPI display support, and consistent theming across the interface

### Installer
- **Improved:** Installation script now provides progress feedback and better error handling

### Shell
- **New:** Cleanly exit the application by long-pressing BACK for 1 second or selecting the Exit menu item

---

## [0.0.25] - 2026-06-12

### Anomaly Detector
- **Fixed:** Fixed 9 concurrency and state management bugs including duplicate monitoring threads, missing error reporting, and proper state cleanup

### Bluetooth
- **New:** FindMy Beacon tool for Apple AirTag-compatible tracking using OpenHaystack BLE advertising, with automatic startup on boot and persistent beacon state

### Core Infrastructure
- **New:** Services can now start automatically on boot through the new ServiceRegistry system

### Documentation
- **New:** Added Architecture Decision Records (ADRs) for Hardware Abstraction Layer and GitHub Actions CI/CD pipeline
- **Docs:** Expanded documentation for service registry, form screen components, and FindMy beacon implementation

### Interface
- **Improved:** Form-based screens now display borders on all editable rows and have more accurate scrollbar positioning
- **Fixed:** Corrected scrolling bug where rapid control changes could misposition the scroll view

### Web Server
- **Improved:** Web server can now start automatically on boot

---

## [0.0.24] - 2026-06-11

### Hardware
- **New:** Infrared (IR) transmit and receive support, enabling tools to send and receive remote control signals and sniff IR protocols

### Input
- **Improved:** Cardputer keyboard responsiveness through improved keyboard mapping

---

## [0.0.23] - 2026-06-10

### Display
- **Fixed:** Screen flickering when running on CardputerZero — flint now renders as a native Wayland surface, eliminating competition with the system compositor that caused frames to strobe

---

## [0.0.21] - 2026-06-10

### General
- **Fixed:** Display flickering on SPI panel
- **New:** Customizable keyboard navigation remapping for Cardputer devices
- **New:** Reaver tool for WPA/WPA2 password security testing
- **Improved:** Installation script now properly configures persistent storage and user permissions
- **Improved:** Database path configuration via environment variable for flexible deployments

---

## [0.0.15] - 2026-06-10

### Core
- **Improved:** Tool errors no longer crash the entire shell—individual tool faults now display as error overlays
- **Fixed:** Race condition where tool cleanup could leave subprocesses running

### Display
- **New:** Console claiming for framebuffer display

### HAL
- **Improved:** Wi-Fi monitor mode now works reliably across different driver types
- **Fixed:** Wi-Fi probe sniffing no longer leaks threads when stopped

### Storage
- **New:** Persistent storage backed by SQLite

### Web
- **Fixed:** File API now requires authentication—prevents unauthorized file access from the network

### Docs
- **Docs:** Clarified authorized-use and legal context throughout documentation and tool warnings

---

## [0.0.12] - 2026-06-08

### Web
- **New:** Password-protected web interface — log in with your own credentials, with session timeouts and brute-force protection
- **New:** Browse, upload, download, rename and delete files directly from your browser
- **New:** Full terminal access from the browser
- **New:** Live system monitor showing device status at a glance
- **New:** The web server can now start automatically on boot
- **Improved:** On-screen function buttons relabeled F1/F2/F3 to match the keyboard

### Roadmap
- **New:** The feature roadmap now links each planned item to its GitHub issue, so you can follow progress

---

## [0.0.11] - 2026-06-07

### General
- **New:** Evil Portal can now share the device's internet connection with connected clients
- **Improved:** CCTV scanner shows a live video stream and a richer camera detail view
- **Improved:** Evil Portal handles network setup and errors more reliably
- **Improved:** The current version is now shown in the status bar

---

## [0.0.9] - 2026-06-07

### General
- **New:** flint can now be published to the CardputerZero Registry, with screenshots and an app icon

---

## [0.0.5] - 2026-06-07

### General
- **New:** A status icon now shows when the web server is set to auto-start
- **Fixed:** Evil Portal no longer fails when started more than once

---

## [0.0.4] - 2026-06-06

### General
- **New:** Installable packages now support armhf and arm64 devices
- **Fixed:** The app now launches correctly in a terminal window
- **Fixed:** Package installation now pulls in all required dependencies automatically
- **Docs:** Added setup instructions and a note on keyboard input permissions

---

## [0.0.3] - 2026-06-06

### General
- **New:** Fonts now load correctly regardless of where flint is installed
- **Docs:** Added installation instructions for both the `.deb` package and building from source

---
