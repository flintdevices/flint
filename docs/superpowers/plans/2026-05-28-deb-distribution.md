# .deb Distribution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the git-clone-based installer with a pre-built `.deb` artifact built by GitHub Actions, published to GitHub Releases, and installed by a revised `install.sh`.

**Architecture:** `packaging/` holds the Debian package templates (control.in, postinst, postrm, wrapper). A new `make deb` target assembles the tree and calls `dpkg-deb --build`. GitHub Actions triggers on `v*.*.*` tags, calls `make deb`, and uploads the artifact. `install.sh` is rewritten to query GitHub API for the latest release, download the `.deb`, and install it via `dpkg -i`.

**Tech Stack:** bash, dpkg-deb, GitHub Actions (`softprops/action-gh-release@v2`), Python `tomllib` (stdlib, 3.11+).

---

## File Map

| Status | Path | Role |
|--------|------|------|
| Create | `packaging/control.in` | Debian control template with `__VERSION__` placeholder |
| Create | `packaging/postinst` | Maintainer script: create venv, pip install |
| Create | `packaging/postrm` | Maintainer script: remove venv and wrapper |
| Create | `packaging/flint.wrapper` | `/usr/local/bin/flint` shell wrapper |
| Modify | `Makefile` | Add `deb` target and `DEB_VERSION` variable |
| Create | `.github/workflows/release.yml` | CI: build .deb on tag, upload to GitHub Release |
| Modify | `scripts/install.sh` | Replace clone/pip with download-and-dpkg flow |

---

## Task 1: packaging/control.in

**Files:**
- Create: `packaging/control.in`

- [ ] **Step 1: Create the control template**

```
Package: flint
Version: __VERSION__
Architecture: all
Maintainer: Flint Devices <contact@flintdevices.io>
Description: Offensive security firmware for M5Stack CardputerZero
Depends: python3 (>= 3.11), python3-pip, python3-venv,
 libjpeg-dev, libfreetype6-dev, libsdl2-dev, libsdl2-image-dev
Recommends: nmap, aircrack-ng, iputils-ping, traceroute, curl,
 wget, dnsutils, mtr-tiny, netcat-openbsd, arp-scan, socat,
 whois, fping, masscan
```

Save verbatim to `packaging/control.in`. The `__VERSION__` token is replaced by `sed` in the Makefile during build.

- [ ] **Step 2: Verify the file looks right**

```bash
cat packaging/control.in
```

Expected: file printed with `__VERSION__` literal on line 3.

- [ ] **Step 3: Commit**

```bash
git add packaging/control.in
git commit -m "feat(dist): add debian control template"
```

---

## Task 2: packaging/postinst

**Files:**
- Create: `packaging/postinst`

- [ ] **Step 1: Create postinst**

```bash
#!/bin/bash
set -e
INSTALL_DIR=/opt/flint
VENV=$INSTALL_DIR/.venv
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip --quiet
"$VENV/bin/pip" install --quiet "$INSTALL_DIR"
```

Save to `packaging/postinst`.

- [ ] **Step 2: Make it executable**

```bash
chmod 755 packaging/postinst
```

- [ ] **Step 3: Verify**

```bash
head -1 packaging/postinst && ls -l packaging/postinst
```

Expected: first line `#!/bin/bash`, permissions `-rwxr-xr-x`.

- [ ] **Step 4: Commit**

```bash
git add packaging/postinst
git commit -m "feat(dist): add postinst maintainer script"
```

---

## Task 3: packaging/postrm

**Files:**
- Create: `packaging/postrm`

- [ ] **Step 1: Create postrm**

```bash
#!/bin/bash
set -e
rm -rf /opt/flint/.venv
rm -f /usr/local/bin/flint
```

Save to `packaging/postrm`.

- [ ] **Step 2: Make it executable**

```bash
chmod 755 packaging/postrm
```

- [ ] **Step 3: Verify**

```bash
ls -l packaging/postrm
```

Expected: permissions `-rwxr-xr-x`.

- [ ] **Step 4: Commit**

```bash
git add packaging/postrm
git commit -m "feat(dist): add postrm maintainer script"
```

---

## Task 4: packaging/flint.wrapper

**Files:**
- Create: `packaging/flint.wrapper`

- [ ] **Step 1: Create the wrapper**

```bash
#!/usr/bin/env bash
export FLINT_TARGET="${FLINT_TARGET:-cardputer}"
exec /opt/flint/.venv/bin/python -m flint "$@"
```

Save to `packaging/flint.wrapper`.

- [ ] **Step 2: Make it executable**

```bash
chmod 755 packaging/flint.wrapper
```

- [ ] **Step 3: Verify**

```bash
ls -l packaging/flint.wrapper
```

Expected: permissions `-rwxr-xr-x`.

- [ ] **Step 4: Commit**

```bash
git add packaging/flint.wrapper
git commit -m "feat(dist): add /usr/local/bin/flint wrapper template"
```

---

## Task 5: Makefile — deb target

**Files:**
- Modify: `Makefile`

- [ ] **Step 1: Write a test that the deb target produces the expected file**

Create `tests/test_deb_build.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
make deb DEB_VERSION=0.0.0-test
DEB=dist/flint_0.0.0-test_all.deb
[ -f "$DEB" ] || { echo "FAIL: $DEB not found"; exit 1; }
# Verify contents
dpkg-deb --contents "$DEB" | grep -q "opt/flint/pyproject.toml"  || { echo "FAIL: pyproject.toml missing"; exit 1; }
dpkg-deb --contents "$DEB" | grep -q "usr/local/bin/flint"       || { echo "FAIL: wrapper missing"; exit 1; }
dpkg-deb --field    "$DEB" Version | grep -q "0.0.0-test"        || { echo "FAIL: version mismatch"; exit 1; }
echo "PASS: .deb build OK"
```

```bash
chmod 755 tests/test_deb_build.sh
```

- [ ] **Step 2: Run the test — expect failure (deb target not yet defined)**

```bash
bash tests/test_deb_build.sh 2>&1 | head -5
```

Expected: `make: *** No rule to make target 'deb'` or similar error.

- [ ] **Step 3: Add the deb target to Makefile**

Append to `Makefile` (after the existing `clean` target):

```makefile
DEB_VERSION ?= $(shell python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")

.PHONY: deb

deb:
	rm -rf dist/deb
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/DEBIAN
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/opt/flint
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin
	cp -r flint tools pyproject.toml flint.desktop \
	    dist/deb/flint_$(DEB_VERSION)_all/opt/flint/
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control.in \
	    > dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/control
	cp packaging/postinst packaging/postrm \
	    dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postinst \
	          dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postrm
	cp packaging/flint.wrapper \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin/flint
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin/flint
	mkdir -p dist
	dpkg-deb --build dist/deb/flint_$(DEB_VERSION)_all \
	    dist/flint_$(DEB_VERSION)_all.deb
	@echo "Built: dist/flint_$(DEB_VERSION)_all.deb"
```

Note: lines under `deb:` must use **tabs**, not spaces.

- [ ] **Step 4: Install dpkg if not present (dev machine only)**

```bash
which dpkg-deb || sudo apt-get install -y dpkg
```

- [ ] **Step 5: Run the test — expect PASS**

```bash
bash tests/test_deb_build.sh
```

Expected output: `PASS: .deb build OK`

- [ ] **Step 6: Add dist/ to .gitignore if not present**

```bash
grep -q '^dist/' .gitignore || echo 'dist/' >> .gitignore
```

- [ ] **Step 7: Commit**

```bash
git add Makefile tests/test_deb_build.sh .gitignore
git commit -m "feat(dist): add make deb target"
```

---

## Task 6: GitHub Actions release workflow

**Files:**
- Create: `.github/workflows/release.yml`

- [ ] **Step 1: Create the workflows directory**

```bash
mkdir -p .github/workflows
```

- [ ] **Step 2: Write the workflow**

```yaml
name: Release

on:
  push:
    tags:
      - 'v*.*.*'

jobs:
  build-deb:
    runs-on: ubuntu-latest
    permissions:
      contents: write

    steps:
      - uses: actions/checkout@v4

      - name: Set version from tag
        run: echo "VERSION=${GITHUB_REF_NAME#v}" >> $GITHUB_ENV

      - name: Install dpkg
        run: sudo apt-get install -y dpkg

      - name: Build .deb
        run: make deb DEB_VERSION=${{ env.VERSION }}

      - name: Create GitHub Release and upload .deb
        uses: softprops/action-gh-release@v2
        with:
          files: dist/flint_${{ env.VERSION }}_all.deb
```

Save to `.github/workflows/release.yml`.

- [ ] **Step 3: Validate YAML syntax**

```bash
python3 -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml'))" && echo "YAML OK"
```

Expected: `YAML OK`

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/release.yml
git commit -m "feat(dist): add GitHub Actions release workflow"
```

---

## Task 7: Rewrite scripts/install.sh

**Files:**
- Modify: `scripts/install.sh`

- [ ] **Step 1: Write a smoke-test for the new install.sh logic**

Create `tests/test_install_sh.sh`:

```bash
#!/usr/bin/env bash
# Smoke-test install.sh argument parsing and version resolution logic.
# Does NOT require root or a real Debian system.
set -euo pipefail

SCRIPT="$(git rev-parse --show-toplevel)/scripts/install.sh"

# Test 1: --version flag is parsed
OUTPUT=$(bash "$SCRIPT" --dry-run --version=1.2.3 2>&1 || true)
echo "$OUTPUT" | grep -q "1.2.3" || { echo "FAIL: --version not reflected in output"; exit 1; }

# Test 2: --minimal flag suppresses net tools message
OUTPUT=$(bash "$SCRIPT" --dry-run --minimal 2>&1 || true)
echo "$OUTPUT" | grep -q "Skipping network tools" || { echo "FAIL: --minimal not respected"; exit 1; }

# Test 3: unknown flag causes exit 1
bash "$SCRIPT" --dry-run --unknown-flag 2>&1 | grep -q "Unknown option" || { echo "FAIL: unknown flag not rejected"; exit 1; }

echo "PASS: install.sh argument parsing OK"
```

```bash
chmod 755 tests/test_install_sh.sh
```

- [ ] **Step 2: Run test — expect failure (--dry-run not yet supported)**

```bash
bash tests/test_install_sh.sh 2>&1 | head -5
```

Expected: failure because `--dry-run` is not recognized by the current script.

- [ ] **Step 3: Rewrite scripts/install.sh**

Replace the full content of `scripts/install.sh` with:

```bash
#!/usr/bin/env bash
# flint-py installer — https://github.com/flintdevices/flint-py
# Usage:
#   curl -sSL https://raw.githubusercontent.com/flintdevices/flint-py/main/scripts/install.sh | sudo bash
#   sudo bash install.sh --minimal          # skip network tools
#   sudo bash install.sh --dev              # install dev/test dependencies
#   sudo bash install.sh --target=emulator  # set FLINT_TARGET in wrapper
#   sudo bash install.sh --version=1.2.3    # pin a specific release
set -euo pipefail

GITHUB_REPO="flintdevices/flint-py"
FLINT_TARGET="cardputer"
INSTALL_NET_TOOLS=1
INSTALL_DEV=0
FLINT_VERSION=""
DRY_RUN=0
APPLAUNCH_DIR="/usr/share/APPLaunch/applications"

for arg in "$@"; do
  case "$arg" in
    --minimal)       INSTALL_NET_TOOLS=0 ;;
    --dev)           INSTALL_DEV=1 ;;
    --target=*)      FLINT_TARGET="${arg#--target=}" ;;
    --version=*)     FLINT_VERSION="${arg#--version=}" ;;
    --dry-run)       DRY_RUN=1 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

# ── helpers ───────────────────────────────────────────────────────────────────

info()    { echo "[flint] $*"; }
success() { echo "[flint] ✓ $*"; }
die()     { echo "[flint] ERROR: $*" >&2; exit 1; }

# ── dry-run short-circuit ─────────────────────────────────────────────────────

if [ "$DRY_RUN" -eq 1 ]; then
  info "Dry run. Target=$FLINT_TARGET version=${FLINT_VERSION:-latest} minimal=$((1-INSTALL_NET_TOOLS)) dev=$INSTALL_DEV"
  [ "$INSTALL_NET_TOOLS" -eq 0 ] && info "Skipping network tools (--minimal)"
  exit 0
fi

# ── pre-flight ────────────────────────────────────────────────────────────────

[ "$EUID" -eq 0 ] || die "Run as root: curl ... | sudo bash"

if [ -f /etc/os-release ]; then
  . /etc/os-release
  case "${ID:-}" in
    debian|ubuntu|raspbian) : ;;
    *)
      case "${ID_LIKE:-}" in
        *debian*|*ubuntu*) : ;;
        *) die "Unsupported distro: ${PRETTY_NAME:-$ID}. Requires Debian/Ubuntu/Raspbian." ;;
      esac
      ;;
  esac
else
  die "/etc/os-release not found. Cannot detect distro."
fi

ARCH="$(uname -m)"
info "Target: ${PRETTY_NAME:-Linux} / $ARCH / FLINT_TARGET=$FLINT_TARGET"

# ── system dependencies ───────────────────────────────────────────────────────

info "Updating package lists..."
apt-get update -qq

BASE_PKGS=(
  dpkg
  python3
  python3-pip
  python3-venv
  libjpeg-dev
  libfreetype6-dev
  libsdl2-dev
  libsdl2-image-dev
  curl
)

NET_PKGS=(
  iputils-ping
  traceroute
  nmap
  wget
  dnsutils
  mtr-tiny
  netcat-openbsd
  arp-scan
  nbtscan
  avahi-utils
  socat
  whois
  fping
  masscan
  aircrack-ng
)

info "Installing base system packages..."
apt-get install -y --no-install-recommends "${BASE_PKGS[@]}"

if [ "$INSTALL_NET_TOOLS" -eq 0 ]; then
  info "Skipping network tools (--minimal)"
else
  info "Installing network tools..."
  apt-get install -y --no-install-recommends "${NET_PKGS[@]}" || \
    info "Some optional network tools could not be installed — continuing."
fi

# ── resolve version ───────────────────────────────────────────────────────────

if [ -z "$FLINT_VERSION" ]; then
  info "Querying latest release from GitHub..."
  FLINT_VERSION=$(curl -fsSL \
    "https://api.github.com/repos/${GITHUB_REPO}/releases/latest" \
    | grep '"tag_name"' | sed 's/.*"v\([^"]*\)".*/\1/')
  [ -n "$FLINT_VERSION" ] || die "Could not determine latest release version."
fi

info "Installing flint v${FLINT_VERSION}..."

# ── download .deb ─────────────────────────────────────────────────────────────

DEB_URL="https://github.com/${GITHUB_REPO}/releases/download/v${FLINT_VERSION}/flint_${FLINT_VERSION}_all.deb"
DEB_TMP="/tmp/flint_${FLINT_VERSION}_all.deb"

info "Downloading ${DEB_URL}..."
curl -fsSL "$DEB_URL" -o "$DEB_TMP" || die "Download failed: ${DEB_URL}"

# ── install .deb ──────────────────────────────────────────────────────────────

info "Installing .deb package (pip install will run in postinst)..."
dpkg -i "$DEB_TMP"
rm -f "$DEB_TMP"

# ── dev dependencies ──────────────────────────────────────────────────────────

if [ "$INSTALL_DEV" -eq 1 ]; then
  info "Installing dev dependencies..."
  /opt/flint/.venv/bin/pip install --quiet "/opt/flint[dev]"
fi

# ── set FLINT_TARGET in wrapper ───────────────────────────────────────────────

if [ "$FLINT_TARGET" != "cardputer" ]; then
  info "Setting FLINT_TARGET=${FLINT_TARGET} in /usr/local/bin/flint..."
  sed -i "s/FLINT_TARGET:-cardputer/FLINT_TARGET:-${FLINT_TARGET}/" /usr/local/bin/flint
fi

# ── APPLaunch registration ────────────────────────────────────────────────────

if [ -d "/usr/share/APPLaunch" ]; then
  info "Registering with APPLaunch..."
  mkdir -p "$APPLAUNCH_DIR"
  cp /opt/flint/flint.desktop "$APPLAUNCH_DIR/flint.desktop"
fi

# ── done ──────────────────────────────────────────────────────────────────────

success "flint v${FLINT_VERSION} installed successfully."
echo
echo "  Run:    flint"
echo "  Update: curl -sSL https://raw.githubusercontent.com/flintdevices/flint-py/main/scripts/install.sh | sudo bash"
echo
```

- [ ] **Step 4: Run the smoke-test — expect PASS**

```bash
bash tests/test_install_sh.sh
```

Expected output: `PASS: install.sh argument parsing OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/install.sh tests/test_install_sh.sh
git commit -m "feat(dist): rewrite install.sh to download and install .deb"
```

---

## Task 8: Final verification

- [ ] **Step 1: Run existing test suite — must still pass**

```bash
make test
```

Expected: all tests pass, no regressions.

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: no errors.

- [ ] **Step 3: Dry-run the full .deb build locally**

```bash
bash tests/test_deb_build.sh
```

Expected: `PASS: .deb build OK`

- [ ] **Step 4: Inspect the built .deb**

```bash
dpkg-deb --info dist/flint_0.0.0-test_all.deb
dpkg-deb --contents dist/flint_0.0.0-test_all.deb
```

Expected: Package=flint, Architecture=all, version=0.0.0-test. Contents should include `opt/flint/pyproject.toml`, `opt/flint/flint/`, `opt/flint/tools/`, `usr/local/bin/flint`.

- [ ] **Step 5: Run all new shell tests**

```bash
bash tests/test_deb_build.sh && bash tests/test_install_sh.sh
```

Expected: both print `PASS`.

- [ ] **Step 6: Final commit**

```bash
git add -A
git commit -m "chore(dist): verify deb build and install.sh smoke tests pass"
```
