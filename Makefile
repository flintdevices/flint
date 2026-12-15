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

.PHONY: setup run run-real run-dev-eink run-cgroup test test-pixie lint clean deploy deploy-fast deploy-require-host run-dev sync-live build-helpers build-helpers-arm64 build-helpers-armhf deb deb-arm64 deb-armhf release changelog check-tools ship i18n-extract i18n-update i18n-check i18n-status i18n-baseline i18n-sync i18n-compile i18n-init

# Binaries referenced by tools/**/*.yaml and tool Dependency() declarations
TOOL_BINARIES := aireplay-ng airodump-ng aplay arp-scan avahi-browse \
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

i18n-extract:
	$(VENV)/bin/python -m flint.lint.i18n_extract

# Re-extract, then merge new/changed messages into every language catalog.
# Changed English text becomes a fuzzy entry (previous msgid kept) for review;
# removed messages are dropped (git history keeps them).
i18n-update: i18n-extract
	@if ls flint/locale/*/LC_MESSAGES/flint.po >/dev/null 2>&1; then \
	  $(VENV)/bin/pybabel update -D flint -i flint/locale/flint.pot -d flint/locale \
	    --ignore-obsolete --previous; \
	else \
	  echo "[i18n] no catalogs to update"; \
	fi

# One command after touching user-visible text: merge new strings into every
# catalog, then list what still needs a translation or a fuzzy review.
i18n-sync: i18n-update
	-$(VENV)/bin/i18n-check

i18n-check:
	$(VENV)/bin/i18n-check

# Rewrite the untranslated baselines (must only shrink; review the diff).
i18n-baseline:
	$(VENV)/bin/i18n-check --update-baseline

i18n-status:
	$(VENV)/bin/i18n-check --status

# make i18n-init LANG_CODE=pt_BR
i18n-init:
	$(VENV)/bin/pybabel init -D flint -i flint/locale/flint.pot -d flint/locale -l $(LANG_CODE)

# .mo files are build artifacts (gitignored): compile before packaging.
i18n-compile:
	@if ls flint/locale/*/LC_MESSAGES/flint.po >/dev/null 2>&1; then \
	  $(VENV)/bin/pybabel compile -D flint -d flint/locale; \
	else \
	  echo "[i18n] no catalogs to compile"; \
	fi

setup:
	python3 -m venv $(VENV)
	$(PIP) install -e ".[dev]"
	@$(MAKE) i18n-compile
	$(PYTHON) -c "import pygame; pygame.init(); pygame.quit(); print('pygame OK')"
	$(PYTHON) -c "import evdev; print('evdev OK')" 2>/dev/null \
	  || echo "[WARN] evdev not available — physical input disabled (normal on macOS/WSL)"
	@$(MAKE) check-tools

run: i18n-compile
	FLINT_TARGET=emulator FLINT_MOCK_HAL=1 FLINT_WEB=1 $(PYTHON) -m flint

run-cgroup: i18n-compile
	systemd-run --user --scope --property=MemoryMax=$(FLINT_MEM_LIMIT) \
	  env FLINT_TARGET=emulator FLINT_MOCK_HAL=1 $(PYTHON) -m flint

run-no-mock: i18n-compile
	FLINT_TARGET=emulator FLINT_MOCK_HAL=0 FLINT_WEB=1 $(PYTHON) -m flint

screenshots:
	$(PYTHON) tools/scripts/capture_screenshots.py

run-real: i18n-compile
	FLINT_TARGET=cardputer $(PYTHON) -m flint

run-dev-eink: i18n-compile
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
	$(RUFF) check . && $(MYPY) flint/ tools/ && $(VENV)/bin/lint-imports && $(VENV)/bin/draw-guard && $(VENV)/bin/shell-override-guard && $(VENV)/bin/key-hint-guard && $(VENV)/bin/raw-color-guard && $(VENV)/bin/daemon-guard && $(VENV)/bin/i18n-guard && $(VENV)/bin/i18n-check

# Two things are required below, not cosmetic, to keep /opt/flint/tools in
# sync with what the running flint actually imports:
# 1. --force-reinstall on the pip step: without it, pip treats a same-version
#    reinstall as already satisfied and skips copying files into
#    site-packages entirely — a module removed from source (e.g.
#    tools/nfc/nfc_ndef_writer.py after it was absorbed into nfc.py) would
#    otherwise keep running from a stale site-packages copy indefinitely,
#    silently shadowing the rsynced source tree with no error to notice.
# 2. Removing build/ and *.egg-info before reinstalling: setuptools' legacy
#    build_py command caches a copy of every package under build/lib/ and
#    does not prune files that no longer exist in source on a later build —
#    so even --force-reinstall alone re-packages orphaned modules straight
#    out of that stale cache. Confirmed on hardware 2026-11-30: nfc_ndef_writer.py
#    and nfc_scan.py kept reappearing in site-packages after --force-reinstall
#    until build/ was deleted first.
# 3. A third gotcha in the same family, not fixed by rsync or the two points
#    above: pip only copies non-.py files into site-packages when they match a
#    glob in pyproject.toml's [tool.setuptools.package-data] for that package.
#    rsync happily puts a new tools/<category>/assets/* file on disk, but pip
#    silently drops it on install if that package has no matching entry —
#    confirmed on hardware 2026-12-01 (tools/nfc/assets/mifare_classic_system_keys.txt,
#    issue #224). tests/test_packaging_assets.py catches this for every
#    tools/*/assets file; add a package-data entry when it fails.
deploy: i18n-compile $(if $(strip $(HOST)),fetch-nexmon-artifacts,deploy-require-host)
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make deploy HOST=pi@<ip>"; exit 1; }
	@set -e; \
	  trap '$(_SSH) $(HOST) "rm -rf /tmp/flint_sync" >/dev/null 2>&1 || true' EXIT; \
	  $(_SSH) $(HOST) "rm -rf /tmp/flint_sync && mkdir -p /tmp/flint_sync/flint /tmp/flint_sync/tools /tmp/flint_sync/pixie /tmp/flint_sync/packaging /tmp/flint_sync/share/images /tmp/flint_sync/nexmon"; \
	  $(_RSYNC) -az --exclude='__pycache__' -e ssh tools/ $(HOST):/tmp/flint_sync/tools/; \
	  $(_RSYNC) -az --exclude='__pycache__' -e ssh flint/ $(HOST):/tmp/flint_sync/flint/; \
	  $(_RSYNC) -az --exclude='__pycache__' -e ssh pixie/ $(HOST):/tmp/flint_sync/pixie/; \
	  $(_RSYNC) -az --exclude='__pycache__' -e ssh packaging/ $(HOST):/tmp/flint_sync/packaging/; \
	  $(_RSYNC) -az -e ssh pyproject.toml flint.desktop $(HOST):/tmp/flint_sync/; \
	  $(_RSYNC) -az -e ssh share/images/flint.png $(HOST):/tmp/flint_sync/share/images/; \
	  $(_RSYNC) -az -e ssh dist/nexmon/ $(HOST):/tmp/flint_sync/nexmon/; \
	  $(_SSH) $(HOST) "set -eu; \
	    applaunch_was_active=0; \
	    if systemctl --user is-active --quiet APPLaunch.service; then applaunch_was_active=1; fi; \
	    trap 'if [ \$$applaunch_was_active -eq 1 ]; then systemctl --user start APPLaunch.service >/dev/null 2>&1 || true; fi; rm -rf /tmp/flint_sync' EXIT; \
	    if [ \$$applaunch_was_active -eq 1 ]; then systemctl --user stop APPLaunch.service; fi; \
	    $(_SUDO) bash -c 'set -euo pipefail; \
	      stage=\$$(mktemp -d /var/tmp/flint-deploy.XXXXXX); \
	      trap \"rm -rf \$$stage\" EXIT; \
	      rsync -a --safe-links --delete /tmp/flint_sync/ \"\$$stage/\"; \
	      chown -R root:root \"\$$stage\"; \
	      chmod -R a-w \"\$$stage\"; \
	      bash \"\$$stage/packaging/deploy.sh\" \"\$$stage\"'"; \
	  echo "Deployed to $(HOST): package runtime and helpers installed, postinst completed, APPLaunch restarted."

deploy-require-host:
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make deploy HOST=pi@<ip>"; exit 1; }

deploy-fast: $(if $(strip $(HOST)),deploy-require-host)
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make deploy HOST=pi@<ip>"; exit 1; }
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync && mkdir -p /tmp/flint_sync/tools /tmp/flint_sync/flint /tmp/flint_sync/pixie"
	$(_RSYNC) -az --exclude='__pycache__' -e ssh tools/ $(HOST):/tmp/flint_sync/tools/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh flint/ $(HOST):/tmp/flint_sync/flint/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh pixie/ $(HOST):/tmp/flint_sync/pixie/
	$(_RSYNC) -az -e ssh pyproject.toml $(HOST):/tmp/flint_sync/pyproject.toml
	$(_SSH) $(HOST) "$(_SUDO) bash -c '\
	  rsync -a --delete /tmp/flint_sync/tools/ /opt/flint/tools/ && \
	  rsync -a --delete /tmp/flint_sync/flint/ /opt/flint/flint/ && \
	  rsync -a --delete /tmp/flint_sync/pixie/ /opt/flint/pixie/ && \
	  cp /tmp/flint_sync/pyproject.toml /opt/flint/pyproject.toml && \
	  chmod 0755 /usr/lib/flint/helpers && \
	  rm -rf /opt/flint/build /opt/flint/*.egg-info && \
	  /opt/flint/.venv/bin/pip install --quiet --no-deps --force-reinstall /opt/flint'"
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync"
	@echo "Deployed to $(HOST):/opt/flint. APPLaunch left running; relaunch flint to pick up changes."

run-dev: i18n-compile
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
# pip step uses --force-reinstall and clears build/ + *.egg-info first for the
# same reasons as `deploy` above.
sync-live: i18n-compile
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make sync-live HOST=flint@<ip> [SSH_PASS=xxx]"; exit 1; }
	$(_SSH) $(HOST) "systemctl --user stop APPLaunch.service 2>/dev/null || true"
	$(_SSH) $(HOST) "$(_SUDO) bash -c 'echo 50 > /sys/class/backlight/backlight/brightness' 2>/dev/null || true"
	$(_SSH) $(HOST) "rm -rf /tmp/flint_sync && mkdir -p /tmp/flint_sync/tools /tmp/flint_sync/flint /tmp/flint_sync/pixie"
	$(_RSYNC) -az --exclude='__pycache__' -e ssh tools/ $(HOST):/tmp/flint_sync/tools/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh flint/ $(HOST):/tmp/flint_sync/flint/
	$(_RSYNC) -az --exclude='__pycache__' -e ssh pixie/ $(HOST):/tmp/flint_sync/pixie/
	$(_RSYNC) -az -e ssh pyproject.toml $(HOST):/tmp/flint_sync/pyproject.toml
	$(_SSH) $(HOST) "$(_SUDO) bash -c '\
	  rsync -a --delete /tmp/flint_sync/tools/ /opt/flint/tools/ && \
	  rsync -a --delete /tmp/flint_sync/flint/ /opt/flint/flint/ && \
	  rsync -a --delete /tmp/flint_sync/pixie/ /opt/flint/pixie/ && \
	  cp /tmp/flint_sync/pyproject.toml /opt/flint/pyproject.toml && \
	  rm -rf /opt/flint/build /opt/flint/*.egg-info && \
	  /opt/flint/.venv/bin/pip install --quiet --no-deps --force-reinstall /opt/flint'"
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
	@current=$$(git branch --show-current); \
	test "$$current" = "develop" || { echo "[ERROR] make release must be run from develop (currently on '$$current'). git checkout develop && git pull first."; exit 1; }
	@echo "Bumping version to $(VERSION)..."
	sed -i 's/^version = ".*"/version = "$(VERSION)"/' pyproject.toml
	git add pyproject.toml
	git commit -m "chore(release): bump version to $(VERSION)"
	git tag v$(VERSION)
	@echo "Tagged v$(VERSION) on develop. Run 'make ship VERSION=$(VERSION)' to push and open the release PR, or push manually: git push origin develop v$(VERSION)"

changelog:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make changelog VERSION=1.2.3"; exit 1; }
	claude --print --model claude-haiku-4-5-20251001 --allowedTools "Bash,Read,Write,Edit" -p "/changelog VERSION=$(VERSION) --write"

ship:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make ship VERSION=1.2.3"; exit 1; }
	$(MAKE) changelog VERSION=$(VERSION)
	$(MAKE) release VERSION=$(VERSION)
	git push origin develop v$(VERSION)
	gh pr create --base main --head develop \
	  --title "release: v$(VERSION)" \
	  --body "Release v$(VERSION). The v$(VERSION) tag is already pushed and building (see Actions) — this PR brings main's history up to date. Merge with a merge commit, not squash, so the tagged commit stays reachable from main."
	@echo "Pushed develop + v$(VERSION) (build already triggered) and opened the release PR against main."

CC_ARM64 ?= aarch64-linux-gnu-gcc
CC_ARMHF ?= arm-linux-gnueabihf-gcc

HELPERS_DIR = packaging/helpers
HELPERS_OUT = dist/helpers
HELPERS_ARM64_OUT = dist/helpers-arm64
HELPERS_ARMHF_OUT = dist/helpers-armhf

HELPER_NAMES := flint-iface-monitor flint-iface-managed flint-ap-up flint-ap-down flint-nat-up flint-nat-down flint-cap-overlay flint-hid-gadget flint-nexmon-activate flint-nexmon-restore flint-nexmon-toggle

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
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-hid-gadget \
	    $(HELPERS_DIR)/flint-hid-gadget.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nexmon-activate \
	    $(HELPERS_DIR)/flint-nexmon-activate.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nexmon-restore \
	    $(HELPERS_DIR)/flint-nexmon-restore.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nexmon-toggle \
	    $(HELPERS_DIR)/flint-nexmon-toggle.c

build-helpers-arm64:
	mkdir -p $(HELPERS_ARM64_OUT)
	$(foreach h,$(HELPER_NAMES),$(CC_ARM64) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_ARM64_OUT)/$(h) $(HELPERS_DIR)/$(h).c;)

build-helpers-armhf:
	mkdir -p $(HELPERS_ARMHF_OUT)
	$(foreach h,$(HELPER_NAMES),$(CC_ARMHF) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_ARMHF_OUT)/$(h) $(HELPERS_DIR)/$(h).c;)

# nexmon (CYW43439, CardputerZero/arm64 only — see flintdevices/nexmon,
# flint-cpz branch). Fetched at .deb build time so the flint repo stays free
# of vendored binaries; pin the tag so builds are reproducible.
NEXMON_RELEASE_TAG ?= cpz-7.95.49-0cc66be0
NEXMON_ASSETS_URL = https://github.com/flintdevices/nexmon/releases/download/$(NEXMON_RELEASE_TAG)
NEXMON_OUT = dist/nexmon

fetch-nexmon-artifacts:
	mkdir -p $(NEXMON_OUT)
	curl -fL -o $(NEXMON_OUT)/cyfmac43439-sdio.49-nexmon.bin \
	    $(NEXMON_ASSETS_URL)/cyfmac43439-sdio.49-nexmon.bin
	curl -fL -o $(NEXMON_OUT)/cyfmac43439-sdio.49-nexmon.clm_blob \
	    $(NEXMON_ASSETS_URL)/cyfmac43439-sdio.49-nexmon.clm_blob
	curl -fL -o $(NEXMON_OUT)/nexutil \
	    $(NEXMON_ASSETS_URL)/nexutil
	chmod 755 $(NEXMON_OUT)/nexutil

deb: build-helpers i18n-compile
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
   $(HELPERS_OUT)/flint-hid-gadget \
	   $(HELPERS_OUT)/flint-nexmon-activate \
	   $(HELPERS_OUT)/flint-nexmon-restore \
	   $(HELPERS_OUT)/flint-nexmon-toggle \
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

deb-arm64: build-helpers-arm64 fetch-nexmon-artifacts i18n-compile
	rm -rf dist/deb-arm64
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/DEBIAN
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/opt/flint
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/bin
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/helpers
	mkdir -p dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/nexmon
	cp $(HELPERS_ARM64_OUT)/flint-iface-monitor \
	   $(HELPERS_ARM64_OUT)/flint-iface-managed \
	   $(HELPERS_ARM64_OUT)/flint-ap-up \
	   $(HELPERS_ARM64_OUT)/flint-ap-down \
	   $(HELPERS_ARM64_OUT)/flint-nat-up \
	   $(HELPERS_ARM64_OUT)/flint-nat-down \
	   $(HELPERS_ARM64_OUT)/flint-cap-overlay \
   $(HELPERS_ARM64_OUT)/flint-hid-gadget \
	   $(HELPERS_ARM64_OUT)/flint-nexmon-activate \
	   $(HELPERS_ARM64_OUT)/flint-nexmon-restore \
	   $(HELPERS_ARM64_OUT)/flint-nexmon-toggle \
	   dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/helpers/
	chmod 755 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/helpers/*
	cp $(NEXMON_OUT)/cyfmac43439-sdio.49-nexmon.bin \
	   $(NEXMON_OUT)/cyfmac43439-sdio.49-nexmon.clm_blob \
	   $(NEXMON_OUT)/nexutil \
	   dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/nexmon/
	chmod 644 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/nexmon/cyfmac43439-sdio.49-nexmon.bin \
	          dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/nexmon/cyfmac43439-sdio.49-nexmon.clm_blob
	chmod 755 dist/deb-arm64/flint_$(DEB_VERSION)_arm64/usr/lib/flint/nexmon/nexutil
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

deb-armhf: build-helpers-armhf i18n-compile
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
   $(HELPERS_ARMHF_OUT)/flint-hid-gadget \
	   $(HELPERS_ARMHF_OUT)/flint-nexmon-activate \
	   $(HELPERS_ARMHF_OUT)/flint-nexmon-restore \
	   $(HELPERS_ARMHF_OUT)/flint-nexmon-toggle \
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
