#!/usr/bin/env bash
# flint installer — https://github.com/flintdevices/flint
# Usage:
#   curl -sSL https://raw.githubusercontent.com/flintdevices/flint/main/scripts/install.sh | sudo bash
#   sudo bash install.sh --minimal          # skip network tools
#   sudo bash install.sh --dev              # install dev/test dependencies
#   sudo bash install.sh --target=emulator  # set FLINT_TARGET in wrapper
#   sudo bash install.sh --version=1.2.3    # pin a specific release
set -euo pipefail

GITHUB_REPO="flintdevices/flint"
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
  aircrack-ng
  arp-scan
  avahi-daemon
  curl
  dnsmasq
  dnsutils
  ettercap-text-only
  fping
  hcxdumptool
  hcxtools
  hostapd
  iputils-ping
  iw
  masscan
  mdk4
  mtr-tiny
  nbtscan
  netcat-openbsd
  nmap
  socat
  traceroute
  wget
  whois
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
echo "  Update: curl -sSL https://raw.githubusercontent.com/flintdevices/flint/main/scripts/install.sh | sudo bash"
echo
