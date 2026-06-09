# Changelog

All notable changes to this project will be documented here.

Format: English only, grouped by tool/scope.
See [docs/releasing.md](docs/releasing.md) for how to generate entries.

---

## [0.0.12] - 2026-06-08

### roadmap
- **New:** Add Issue column with GitHub issue links for all Planned/Partial features

### web
- **New:** Implement shared runtime state for web server and enhance web server tool with autostart functionality
- **New:** Add credential form to web_server_tool with FocusRing and AuthManager
- **New:** Add auth middleware, /api/auth/* endpoints to FlintWebServer
- **New:** Split index.html into app.css / app.js; add login.html
- **New:** Add AuthManager with PBKDF2 credentials, session tokens, rate limiting
- **New:** Add FILES tab with full file manager — navigate, download, upload, rename, delete, new folder
- **New:** Add download, delete, rename, mkdir, upload endpoints with tests
- **New:** Add file API module with directory listing
- **New:** Update function button labels from KEY1/KEY2/KEY3 to F1/F2/F3 and adjust styles
- **New:** Add /api/sysinfo endpoint and system monitor panel
- **New:** Add browser terminal via xterm.js + PTY WebSocket
- **New:** Add KEY1/KEY2/KEY3 function buttons to web UI

---

## [0.0.11] - 2026-06-07

### System
- **New:** Implement live MJPEG streaming and enhance camera detail view in CCTV scanner
- **New:** Add allow_internet parameter to EvilPortalTool for network configuration
- **New:** Enhance error handling and improve network setup in EvilPortalTool
- **New:** Add version display to status bar and include version in status API response

---

## [0.0.9] - 2026-06-07

### System
- **New:** Enhance publish workflow by adding screenshots and icon
- **New:** Add workflow for publishing to CardputerZero Registry and update maintainer information

---

## [0.0.5] - 2026-06-07

### evil_portal
- **Fixed:** Prevent multiple portal instances and improve error handling for HTTP server

### main
- **New:** Add status icon for web auto start in context

---

## [0.0.4] - 2026-06-06

### desktop
- **Fixed:** Set Terminal to true for flint application

### packaging
- **New:** Add support for armhf architecture and update dependencies
- **New:** Update dependencies for armhf and arm64 architectures
- **Fixed:** Update post-install script to install pip dependencies correctly
- **Fixed:** Add python3-setuptools dependency to control files

### System
- **Docs:** Update installation instructions and add keyboard input permissions note

---

## [0.0.3] - 2026-06-06

### makefile
- **New:** add run-cgroup target with memory limit

### readme
- **Docs:** update installation instructions and APPLaunch integration details
- **Docs:** add installation section with .deb and from-source instructions

### theme
- **New:** implement dynamic font directory resolution for asset loading

---
