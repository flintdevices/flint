VENV := .venv
FLINT_MEM_LIMIT ?= 128M
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy

DEV_TARGET   ?= rpi3b
DEV_HEADLESS ?= 1
DEV_WEB      ?= 1
DEV_KEYBOARD_DEVICE ?= /dev/input/cardputerzero-kbd
SSH_PASS     ?=
_SSH  = $(if $(SSH_PASS),sshpass -p "$(SSH_PASS)" ssh,ssh)
_RSYNC = $(if $(SSH_PASS),sshpass -p "$(SSH_PASS)" rsync,rsync)
_SUDO = $(if $(SSH_PASS),echo '$(SSH_PASS)' | sudo -S,sudo)

.PHONY: setup run run-real run-dev-eink run-cgroup test test-pixie lint clean deploy run-dev sync-live build-helpers build-helpers-arm64 build-helpers-armhf deb ir-db deb-arm64 deb-armhf release changelog check-tools ship

# Binaries referenced by tools/**/*.yaml and tool Dependency() declarations
TOOL_BINARIES := aireplay-ng airodump-ng arp-scan avahi-browse \
  bettercap bleah bluetoothctl btmon curl dig dnsmasq ettercap fping \
  gatttool hcxdumptool hostapd iw kismet masscan mdk4 mtr nbtscan nc \
  nmap nmcli nslookup ping socat tracepath traceroute ubertooth-btle \
  wavemon wget whois

check-tools:
	@echo "Checking tool binaries declared in tools/**/*.yaml..."
	@missing=""; \
	for bin in $(TOOL_BINARIES); do \
	  if command -v $$bin >/dev/null 2>&1; then \
	    echo "  [OK]   $$bin"; \
	  else \
	    echo "  [MISS] $$bin"; \
	    missing="$$missing $$bin"; \
	  fi; \
	done; \
	if [ -n "$$missing" ]; then \
	  echo ""; \
	  echo "[WARN] Missing binaries (tools will not run on this host):$$missing"; \
	else \
	  echo "All tool binaries present."; \
	fi

setup:
	python3 -m venv $(VENV)
	$(PIP) install -e ".[dev]"
	$(PYTHON) -c "import pygame; pygame.init(); pygame.quit(); print('pygame OK')"
	$(PYTHON) -c "import evdev; print('evdev OK')" 2>/dev/null \
	  || echo "[WARN] evdev not available — physical input disabled (normal on macOS/WSL)"
	@$(MAKE) check-tools

run:
	FLINT_TARGET=emulator FLINT_MOCK_HAL=1 FLINT_WEB=1 $(PYTHON) -m flint

run-cgroup:
	systemd-run --user --scope --property=MemoryMax=$(FLINT_MEM_LIMIT) \
	  env FLINT_TARGET=emulator FLINT_MOCK_HAL=1 $(PYTHON) -m flint

run-no-mock:
	FLINT_TARGET=emulator FLINT_MOCK_HAL=0 FLINT_WEB=1 $(PYTHON) -m flint

screenshots:
	$(PYTHON) tools/scripts/capture_screenshots.py

run-real:
	FLINT_TARGET=cardputer $(PYTHON) -m flint

run-dev-eink:
	$(MAKE) run-dev DEV_TARGET=rpi3b-eink DEV_HEADLESS=0 DEV_WEB=1

test:
	FLINT_MOCK_HAL=1 PYTHONPATH=$(CURDIR) $(PYTEST) tests/ -v

test-pixie:
	@python3 -m venv /tmp/pixie-isolated-venv
	@/tmp/pixie-isolated-venv/bin/pip install -q pillow pytest
	@/tmp/pixie-isolated-venv/bin/pip install -q -e pixie/
	@/tmp/pixie-isolated-venv/bin/pytest pixie/tests/ -v
	@rm -rf /tmp/pixie-isolated-venv

lint:
	$(RUFF) check . && $(MYPY) flint/ tools/ && $(VENV)/bin/lint-imports && $(VENV)/bin/draw-guard && $(VENV)/bin/shell-override-guard && $(VENV)/bin/key-hint-guard && $(VENV)/bin/raw-color-guard && $(VENV)/bin/daemon-guard

deploy:
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make deploy HOST=pi@<ip>"; exit 1; }
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync && mkdir -p /tmp/flint_sync/tools /tmp/flint_sync/flint /tmp/flint_sync/pixie"
	$(_RSYNC) -az --exclude='__pycache__' -e ssh tools/ $(HOST):/tmp/flint_sync/tools/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh flint/ $(HOST):/tmp/flint_sync/flint/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh pixie/ $(HOST):/tmp/flint_sync/pixie/
	$(_SSH) $(HOST) "$(_SUDO) bash -c '\
	  rsync -a --delete /tmp/flint_sync/tools/ /opt/flint/tools/ && \
	  rsync -a --delete /tmp/flint_sync/flint/ /opt/flint/flint/ && \
	  rsync -a --delete /tmp/flint_sync/pixie/ /opt/flint/pixie/ && \
	  /opt/flint/.venv/bin/pip install --quiet --no-deps /opt/flint'"
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync"
	@echo "Deployed to $(HOST):/opt/flint. APPLaunch left running; relaunch flint to pick up changes."

run-dev:
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make run-dev HOST=pi@<ip> [SSH_PASS=xxx] [DEV_TARGET=rpi3b] [DEV_HEADLESS=1] [DEV_WEB=1] [DEV_KEYBOARD_DEVICE=/dev/input/cardputerzero-kbd]"; exit 1; }
	$(_RSYNC) -az --exclude='.venv' --exclude='__pycache__' --exclude='.git' \
	  . $(HOST):/tmp/flint-dev/
	$(_SSH) $(HOST) "cd /tmp/flint-dev && pip3 install --break-system-packages -e . 2>&1; pip3 show websockets >/dev/null 2>&1 || pip3 install --break-system-packages websockets"
	$(_SSH) $(HOST) "cd /tmp/flint-dev/packaging/helpers && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-iface-monitor flint-iface-monitor.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-iface-managed flint-iface-managed.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-ap-up flint-ap-up.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-ap-down flint-ap-down.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-nat-up flint-nat-up.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-nat-down flint-nat-down.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-cap-overlay flint-cap-overlay.c"
	$(_SSH) $(HOST) "$(_SUDO) mkdir -p /usr/lib/flint/helpers && \
	  $(_SUDO) install -o root -g root -m 4755 \
	  /tmp/flint-iface-monitor /tmp/flint-iface-managed \
	  /tmp/flint-ap-up /tmp/flint-ap-down \
	  /tmp/flint-nat-up /tmp/flint-nat-down /tmp/flint-cap-overlay \
	  /usr/lib/flint/helpers/"
	$(_SSH) $(HOST) "if command -v setcap >/dev/null || [ -x /sbin/setcap ]; then \
	  $(_SUDO) /sbin/setcap cap_net_raw=eip \$$(which python3) || echo '[WARN] setcap python3 failed'; \
	  for b in /usr/sbin/arp-scan /usr/sbin/iw /usr/bin/nmap; do \
	    [ -f \"\$$b\" ] && $(_SUDO) /sbin/setcap cap_net_raw,cap_net_admin=eip \"\$$b\" || true; \
	  done; \
	else \
	  echo '[WARN] setcap not available — raw socket tools will need sudo'; \
	fi"
	$(_SSH) -t $(HOST) "systemctl --user stop APPLaunch.service 2>/dev/null || true; \
	  trap 'systemctl --user start APPLaunch.service 2>/dev/null || true' EXIT; \
	  cd /tmp/flint-dev && \
	  PATH=/usr/sbin:/usr/local/sbin:/sbin:\$$PATH \
	  FLINT_TARGET=$(DEV_TARGET) \
	  FLINT_HEADLESS=$(DEV_HEADLESS) \
	  FLINT_WEB=$(DEV_WEB) \
	  FLINT_KEYBOARD_DEVICE=$(DEV_KEYBOARD_DEVICE) \
	  python3 -m flint"

# Quick-iteration sync for a device that already has the .deb installed
# (/opt/flint + its venv). Unlike `run-dev` (full temp checkout + fresh
# pip install), this refreshes the existing install in place — faster for
# testing a source change without a full deb rebuild/reinstall cycle.
# Always stops APPLaunch.service first: running flint manually alongside
# APPLaunch fights over the same framebuffer/Wayland surface and flickers.
# Also forces the backlight to 50% (ADR-0008: raw sysfs write, same path as
# FlintHAL.sys_backlight()) — with APPLaunch stopped, nothing else is driving
# it and the panel goes black until flint is started manually.
sync-live:
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make sync-live HOST=flint@<ip> [SSH_PASS=xxx]"; exit 1; }
	$(_SSH) $(HOST) "systemctl --user stop APPLaunch.service 2>/dev/null || true"
	$(_SSH) $(HOST) "$(_SUDO) bash -c 'echo 50 > /sys/class/backlight/backlight/brightness' 2>/dev/null || true"
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync && mkdir -p /tmp/flint_sync/tools /tmp/flint_sync/flint /tmp/flint_sync/pixie"
	$(_RSYNC) -az --exclude='__pycache__' -e ssh tools/ $(HOST):/tmp/flint_sync/tools/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh flint/ $(HOST):/tmp/flint_sync/flint/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh pixie/ $(HOST):/tmp/flint_sync/pixie/
	$(_SSH) $(HOST) "$(_SUDO) bash -c '\
	  rsync -a --delete /tmp/flint_sync/tools/ /opt/flint/tools/ && \
	  rsync -a --delete /tmp/flint_sync/flint/ /opt/flint/flint/ && \
	  rsync -a --delete /tmp/flint_sync/pixie/ /opt/flint/pixie/ && \
	  /opt/flint/.venv/bin/pip install --quiet --no-deps /opt/flint'"
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync"
	@echo "Synced to $(HOST):/opt/flint. Backlight set to 50%. APPLaunch is stopped — start flint manually to test, then:"
	@echo "  ssh $(HOST) 'systemctl --user start APPLaunch.service'"

clean:
	rm -rf $(VENV) __pycache__ .pytest_cache .mypy_cache
	find . -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
	find . -name '*.pyc' -delete 2>/dev/null || true

DEB_VERSION ?= $(shell python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")

release:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make release VERSION=1.2.3"; exit 1; }
	@echo "Bumping version to $(VERSION)..."
	sed -i 's/^version = ".*"/version = "$(VERSION)"/' pyproject.toml
	git add pyproject.toml
	git commit -m "chore(release): bump version to $(VERSION)"
	git tag v$(VERSION)
	@echo "Tagged v$(VERSION). Push with: git push origin main v$(VERSION)"

changelog:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make changelog VERSION=1.2.3"; exit 1; }
	claude --print --model claude-haiku-4-5-20251001 --allowedTools "Bash,Read,Write,Edit" -p "/changelog VERSION=$(VERSION) --write"

ship:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make ship VERSION=1.2.3"; exit 1; }
	$(MAKE) changelog VERSION=$(VERSION)
	$(MAKE) release VERSION=$(VERSION)
	git push origin main v$(VERSION)

CC_ARM64 ?= aarch64-linux-gnu-gcc
CC_ARMHF ?= arm-linux-gnueabihf-gcc

HELPERS_DIR = packaging/helpers
HELPERS_OUT = dist/helpers
HELPERS_ARM64_OUT = dist/helpers-arm64
HELPERS_ARMHF_OUT = dist/helpers-armhf

HELPER_NAMES := flint-iface-monitor flint-iface-managed flint-ap-up flint-ap-down flint-nat-up flint-nat-down flint-cap-overlay

build-helpers:
	mkdir -p $(HELPERS_OUT)
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-iface-monitor \
	    $(HELPERS_DIR)/flint-iface-monitor.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-iface-managed \
	    $(HELPERS_DIR)/flint-iface-managed.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-ap-up \
	    $(HELPERS_DIR)/flint-ap-up.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-ap-down \
	    $(HELPERS_DIR)/flint-ap-down.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nat-up \
	    $(HELPERS_DIR)/flint-nat-up.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nat-down \
	    $(HELPERS_DIR)/flint-nat-down.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-cap-overlay \
	    $(HELPERS_DIR)/flint-cap-overlay.c

build-helpers-arm64:
	mkdir -p $(HELPERS_ARM64_OUT)
	$(foreach h,$(HELPER_NAMES),$(CC_ARM64) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_ARM64_OUT)/$(h) $(HELPERS_DIR)/$(h).c;)

build-helpers-armhf:
	mkdir -p $(HELPERS_ARMHF_OUT)
	$(foreach h,$(HELPER_NAMES),$(CC_ARMHF) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_ARMHF_OUT)/$(h) $(HELPERS_DIR)/$(h).c;)

deb: build-helpers
	rm -rf dist/deb
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/DEBIAN
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/opt/flint
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/bin
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/lib/flint/helpers
	cp $(HELPERS_OUT)/flint-iface-monitor \
	   $(HELPERS_OUT)/flint-iface-managed \
	   $(HELPERS_OUT)/flint-ap-up \
	   $(HELPERS_OUT)/flint-ap-down \
	   $(HELPERS_OUT)/flint-nat-up \
	   $(HELPERS_OUT)/flint-nat-down \
	   $(HELPERS_OUT)/flint-cap-overlay \
	   dist/deb/flint_$(DEB_VERSION)_all/usr/lib/flint/helpers/
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/usr/lib/flint/helpers/*
	cp -r flint tools pixie pyproject.toml flint.desktop \
	    dist/deb/flint_$(DEB_VERSION)_all/opt/flint/
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/opt/flint/share/images
	cp share/images/flint.png \
	    dist/deb/flint_$(DEB_VERSION)_all/opt/flint/share/images/flint.png
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/share/flint/codegotchi/hooks
	cp packaging/codegotchi/hooks/codegotchi_hook.sh \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/share/flint/codegotchi/hooks/codegotchi_hook.sh
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/usr/share/flint/codegotchi/hooks/codegotchi_hook.sh
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/share/APPLaunch/applications
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/share/APPLaunch/share/images
	cp flint.desktop \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/share/APPLaunch/applications/flint.desktop
	cp share/images/flint.png \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/share/APPLaunch/share/images/flint.png
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control.in \
	    > dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/control
	cp packaging/postinst packaging/postrm \
	    dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postinst \
	          dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postrm
	cp packaging/flint.wrapper \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/bin/flint
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/usr/bin/flint
	mkdir -p dist
	dpkg-deb --root-owner-group --build dist/deb/flint_$(DEB_VERSION)_all \
	    dist/flint_$(DEB_VERSION)_all.deb
	@echo "Built: dist/flint_$(DEB_VERSION)_all.deb"

# Optional database package for IR Remote > Saved remotes. Source: a Flipper-IRDB checkout (CC0).
#   make ir-db IRDB=~/git/Flipper-IRDB
IRDB ?= $(HOME)/git/Flipper-IRDB
ir-db:
	@test -d "$(IRDB)" || { echo "IRDB not found: $(IRDB) (set IRDB=<Flipper-IRDB checkout>)"; exit 1; }
	rm -rf dist/ir-db
	mkdir -p dist/ir-db/flint-ir-db_$(DEB_VERSION)_all/DEBIAN \
	         dist/ir-db/flint-ir-db_$(DEB_VERSION)_all/usr/share/flint/ir \
	         dist/ir-db/flint-ir-db_$(DEB_VERSION)_all/usr/share/doc/flint-ir-db
	cd "$(IRDB)" && find . -name '*.ir' -not -path './.git/*' -print0 | \
	    cpio --null -pdm "$(CURDIR)/dist/ir-db/flint-ir-db_$(DEB_VERSION)_all/usr/share/flint/ir" 2>/dev/null
	cp "$(IRDB)/LICENSE" dist/ir-db/flint-ir-db_$(DEB_VERSION)_all/usr/share/doc/flint-ir-db/copyright
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control-ir-db.in \
	    > dist/ir-db/flint-ir-db_$(DEB_VERSION)_all/DEBIAN/control
	mkdir -p dist
	dpkg-deb --root-owner-group -Zxz --build dist/ir-db/flint-ir-db_$(DEB_VERSION)_all \
	    dist/flint-ir-db_$(DEB_VERSION)_all.deb
	@echo "Built: dist/flint-ir-db_$(DEB_VERSION)_all.deb"

deb-arm64: build-helpers-arm64
	rm -rf dist/deb-arm64
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/DEBIAN
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/opt/flint
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/bin
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/helpers
	cp $(HELPERS_ARM64_OUT)/flint-iface-monitor \
	   $(HELPERS_ARM64_OUT)/flint-iface-managed \
	   $(HELPERS_ARM64_OUT)/flint-ap-up \
	   $(HELPERS_ARM64_OUT)/flint-ap-down \
	   $(HELPERS_ARM64_OUT)/flint-nat-up \
	   $(HELPERS_ARM64_OUT)/flint-nat-down \
	   $(HELPERS_ARM64_OUT)/flint-cap-overlay \
	   dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/helpers/
	chmod 755 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/helpers/*
	cp -r flint tools pixie pyproject.toml flint.desktop \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/opt/flint/
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/opt/flint/share/images
	cp share/images/flint.png \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/opt/flint/share/images/flint.png
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/flint/codegotchi/hooks
	cp packaging/codegotchi/hooks/codegotchi_hook.sh \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/flint/codegotchi/hooks/codegotchi_hook.sh
	chmod 755 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/flint/codegotchi/hooks/codegotchi_hook.sh
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/APPLaunch/applications
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/APPLaunch/share/images
	cp flint.desktop \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/APPLaunch/applications/flint.desktop
	cp share/images/flint.png \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/share/APPLaunch/share/images/flint.png
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control-arm64.in \
	    > dist/deb-arm64/flint_$(DEB_VERSION)_arm64/DEBIAN/control
	cp packaging/postinst packaging/postrm \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/DEBIAN/
	chmod 755 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/DEBIAN/postinst \
	          dist/deb-arm64/flint_$(DEB_VERSION)_arm64/DEBIAN/postrm
	cp packaging/flint.wrapper \
	    dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/bin/flint
	chmod 755 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/bin/flint
	mkdir -p dist
	dpkg-deb --root-owner-group --build dist/deb-arm64/flint_$(DEB_VERSION)_arm64 \
	    dist/flint_$(DEB_VERSION)_arm64.deb
	@echo "Built: dist/flint_$(DEB_VERSION)_arm64.deb"

deb-armhf: build-helpers-armhf
	rm -rf dist/deb-armhf
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/DEBIAN
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/opt/flint
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/bin
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/lib/flint/helpers
	cp $(HELPERS_ARMHF_OUT)/flint-iface-monitor \
	   $(HELPERS_ARMHF_OUT)/flint-iface-managed \
	   $(HELPERS_ARMHF_OUT)/flint-ap-up \
	   $(HELPERS_ARMHF_OUT)/flint-ap-down \
	   $(HELPERS_ARMHF_OUT)/flint-nat-up \
	   $(HELPERS_ARMHF_OUT)/flint-nat-down \
	   $(HELPERS_ARMHF_OUT)/flint-cap-overlay \
	   dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/lib/flint/helpers/
	chmod 755 dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/lib/flint/helpers/*
	cp -r flint tools pixie pyproject.toml flint.desktop \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/opt/flint/
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/opt/flint/share/images
	cp share/images/flint.png \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/opt/flint/share/images/flint.png
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/flint/codegotchi/hooks
	cp packaging/codegotchi/hooks/codegotchi_hook.sh \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/flint/codegotchi/hooks/codegotchi_hook.sh
	chmod 755 dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/flint/codegotchi/hooks/codegotchi_hook.sh
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/APPLaunch/applications
	mkdir -p dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/APPLaunch/share/images
	cp flint.desktop \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/APPLaunch/applications/flint.desktop
	cp share/images/flint.png \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/share/APPLaunch/share/images/flint.png
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control-armhf.in \
	    > dist/deb-armhf/flint_$(DEB_VERSION)_armhf/DEBIAN/control
	cp packaging/postinst packaging/postrm \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/DEBIAN/
	chmod 755 dist/deb-armhf/flint_$(DEB_VERSION)_armhf/DEBIAN/postinst \
	          dist/deb-armhf/flint_$(DEB_VERSION)_armhf/DEBIAN/postrm
	cp packaging/flint.wrapper \
	    dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/bin/flint
	chmod 755 dist/deb-armhf/flint_$(DEB_VERSION)_armhf/usr/bin/flint
	mkdir -p dist
	dpkg-deb --root-owner-group --build dist/deb-armhf/flint_$(DEB_VERSION)_armhf \
	    dist/flint_$(DEB_VERSION)_armhf.deb
	@echo "Built: dist/flint_$(DEB_VERSION)_armhf.deb"
