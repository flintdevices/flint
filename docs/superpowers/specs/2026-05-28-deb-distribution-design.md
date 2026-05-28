# Distribution via .deb — Design Spec

**Date:** 2026-05-28  
**Status:** Approved

## Problem

The current `install.sh` clones the repo and runs `pip install` at install time.
On resource-constrained hardware (CardputerZero, RPi 3B) this is slow, non-reproducible,
and requires both git and PyPI access.

## Goal

Replace the git-clone-based installer with a pre-built `.deb` artifact published to
GitHub Releases. The `install.sh` becomes a thin wrapper that resolves the latest
release, downloads the `.deb`, and installs it via `dpkg -i`.

## Architecture

### Package layout (`arch=all`)

```
flint_<version>_all/
├── DEBIAN/
│   ├── control     — metadata, Depends, Recommends
│   ├── postinst    — creates /opt/flint/.venv, runs pip install /opt/flint
│   └── postrm      — removes /opt/flint/.venv and /usr/local/bin/flint
├── opt/
│   └── flint/
│       ├── flint/          — Python package
│       ├── tools/          — tool modules
│       ├── pyproject.toml
│       └── flint.desktop
└── usr/
    └── local/
        └── bin/
            └── flint       — shell wrapper: exec /opt/flint/.venv/bin/python -m flint "$@"
```

`arch=all` because the Python code is platform-independent. Native extension wheels
(Pillow, pygame, scapy) are compiled by `pip install` inside `postinst`, which runs on
the target hardware and produces the correct architecture automatically.

### DEBIAN/control

```
Package: flint
Version: <version>
Architecture: all
Maintainer: Flint Devices <contact@flintdevices.io>
Description: Offensive security firmware for M5Stack CardputerZero
Depends: python3 (>= 3.11), python3-pip, python3-venv,
 libjpeg-dev, libfreetype6-dev, libsdl2-dev, libsdl2-image-dev
Recommends: nmap, aircrack-ng, iputils-ping, traceroute, curl,
 wget, dnsutils, mtr-tiny, netcat-openbsd, arp-scan, socat,
 whois, fping, masscan
```

`Recommends` (not `Depends`) for net tools so `--minimal` installs remain possible
without modifying the package itself.

### DEBIAN/postinst

```bash
#!/bin/bash
set -e
INSTALL_DIR=/opt/flint
VENV=$INSTALL_DIR/.venv
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip --quiet
"$VENV/bin/pip" install --quiet "$INSTALL_DIR"
```

### DEBIAN/postrm

```bash
#!/bin/bash
set -e
rm -rf /opt/flint/.venv
rm -f /usr/local/bin/flint
```

### /usr/local/bin/flint wrapper

```bash
#!/usr/bin/env bash
export FLINT_TARGET="${FLINT_TARGET:-cardputer}"
exec /opt/flint/.venv/bin/python -m flint "$@"
```

## Build pipeline

### New Makefile target

```makefile
DEB_VERSION ?= $(shell python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")

deb:
	rm -rf dist/deb
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/DEBIAN
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/opt/flint
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin
	# Copy source
	cp -r flint tools pyproject.toml flint.desktop \
	    dist/deb/flint_$(DEB_VERSION)_all/opt/flint/
	# Generate control
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control.in \
	    > dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/control
	# Copy maintainer scripts
	cp packaging/postinst packaging/postrm \
	    dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postinst \
	          dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postrm
	# Install wrapper
	cp packaging/flint.wrapper \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin/flint
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin/flint
	# Build
	mkdir -p dist
	dpkg-deb --build dist/deb/flint_$(DEB_VERSION)_all \
	    dist/flint_$(DEB_VERSION)_all.deb
	@echo "Built: dist/flint_$(DEB_VERSION)_all.deb"
```

### New files under `packaging/`

| File | Purpose |
|------|---------|
| `packaging/control.in` | Template with `__VERSION__` placeholder |
| `packaging/postinst` | venv creation + pip install |
| `packaging/postrm` | cleanup on uninstall |
| `packaging/flint.wrapper` | `/usr/local/bin/flint` shell wrapper |

### GitHub Actions (`.github/workflows/release.yml`)

Triggered on push of a tag matching `v*.*.*`.

```yaml
on:
  push:
    tags: ['v*.*.*']

jobs:
  build-deb:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Set version
        run: echo "VERSION=${GITHUB_REF_NAME#v}" >> $GITHUB_ENV

      - name: Install dpkg-deb
        run: sudo apt-get install -y dpkg

      - name: Build .deb
        run: make deb DEB_VERSION=${{ env.VERSION }}

      - name: Create GitHub Release and upload .deb
        uses: softprops/action-gh-release@v2
        with:
          files: dist/flint_${{ env.VERSION }}_all.deb
```

## install.sh (revised flow)

The overall structure is preserved. The git-clone block is replaced:

```
1.  Detect distro (existing logic, unchanged)
2.  apt-get install: dpkg python3 python3-pip python3-venv libjpeg-dev
                     libfreetype6-dev libsdl2-dev libsdl2-image-dev
3.  Resolve version:
      if --version=X.Y.Z flag → use it
      else → query GitHub API for latest release tag
4.  Download: curl -fsSL .../releases/download/vVERSION/flint_VERSION_all.deb
5.  dpkg -i /tmp/flint.deb   (postinst runs pip install inside)
6.  If --minimal=0: apt-get install net tools (existing list, best-effort)
7.  If --dev=1: /opt/flint/.venv/bin/pip install /opt/flint[dev]
8.  APPLaunch registration (existing logic, unchanged)
```

### Flags

| Flag | Behaviour |
|------|-----------|
| `--minimal` | Skip net tools (existing) |
| `--dev` | Install dev deps after .deb install (existing, adapted) |
| `--target=` | Sets `FLINT_TARGET` env in wrapper (existing) |
| `--version=X.Y.Z` | **New** — pin a specific release instead of latest |

## What is NOT changing

- The tool contract (`@flint_tool`, `init/deinit/render/on_key`) — untouched.
- The HAL abstraction and mock requirement — untouched.
- `make run`, `make test`, `make lint` — untouched.
- The `flint.desktop` file — copied into the package as-is.
- APPLaunch registration in `install.sh` — logic preserved.

## Out of scope

- apt repository (PPA, packagecloud) — future work.
- ARM cross-compilation in CI — not needed because `arch=all`; deps compile on device.
- Offline / bundled-venv variant — deferred; internet available at install time.
