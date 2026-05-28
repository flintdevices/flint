#!/usr/bin/env bash
# flint-py installer — https://github.com/flintdevices/flint-py
# Usage:
#   curl -sSL https://raw.githubusercontent.com/flintdevices/flint-py/main/scripts/install.sh | sudo bash
#   sudo bash install.sh --minimal          # skip network tools
#   sudo bash install.sh --dev              # include dev/test dependencies
#   sudo bash install.sh --target=emulator  # launch in emulator mode
set -euo pipefail

REPO_URL="https://github.com/flintdevices/flint-py.git"
INSTALL_DIR="/usr/share/flint"
BIN_PATH="/usr/local/bin/flint"
APPLAUNCH_DIR="/usr/share/APPLaunch/applications"

FLINT_TARGET="cardputer"
INSTALL_NET_TOOLS=1
INSTALL_DEV=0

for arg in "$@"; do
  case "$arg" in
    --minimal)       INSTALL_NET_TOOLS=0 ;;
    --dev)           INSTALL_DEV=1 ;;
    --target=*)      FLINT_TARGET="${arg#--target=}" ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

# ── helpers ──────────────────────────────────────────────────────────────────

info()    { echo "[flint] $*"; }
success() { echo "[flint] ✓ $*"; }
die()     { echo "[flint] ERROR: $*" >&2; exit 1; }

# ── pre-flight ────────────────────────────────────────────────────────────────

[ "$EUID" -eq 0 ] || die "Run as root: curl ... | sudo bash"

if [ -f /etc/os-release ]; then
  . /etc/os-release
  case "${ID:-}" in
    debian|ubuntu|raspbian) : ;;
    *)
      # ID_LIKE covers derivatives (e.g. kali, parrot, armbian)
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
  git
  python3
  python3-pip
  python3-venv
  libjpeg-dev
  libfreetype6-dev
  libsdl2-dev
  libsdl2-image-dev
)

NET_PKGS=(
  iputils-ping
  traceroute
  nmap
  curl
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

if [ "$INSTALL_NET_TOOLS" -eq 1 ]; then
  info "Installing network tools..."
  # Best-effort: some tools may not exist on all distro versions
  apt-get install -y --no-install-recommends "${NET_PKGS[@]}" || \
    info "Some optional network tools could not be installed — continuing."
fi

# ── fetch project ─────────────────────────────────────────────────────────────

if [ -d "$INSTALL_DIR/.git" ]; then
  info "Updating existing installation at $INSTALL_DIR..."
  git -C "$INSTALL_DIR" fetch --depth 1 origin HEAD
  git -C "$INSTALL_DIR" reset --hard FETCH_HEAD
else
  info "Cloning flint-py to $INSTALL_DIR..."
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

# ── python environment ────────────────────────────────────────────────────────

VENV="$INSTALL_DIR/.venv"
PYTHON="$VENV/bin/python"
PIP="$VENV/bin/pip"

info "Creating Python virtual environment..."
python3 -m venv "$VENV"
"$PIP" install --upgrade pip --quiet

if [ "$INSTALL_DEV" -eq 1 ]; then
  info "Installing flint-py with dev dependencies..."
  "$PIP" install --quiet "$INSTALL_DIR[dev]"
else
  info "Installing flint-py..."
  "$PIP" install --quiet "$INSTALL_DIR"
fi

# ── /usr/local/bin/flint wrapper ──────────────────────────────────────────────

info "Installing flint command to $BIN_PATH..."
cat > "$BIN_PATH" <<EOF
#!/usr/bin/env bash
export FLINT_TARGET="${FLINT_TARGET}"
exec "$PYTHON" -m flint "\$@"
EOF
chmod +x "$BIN_PATH"

# ── APPLaunch registration ────────────────────────────────────────────────────

if [ -d "/usr/share/APPLaunch" ]; then
  info "Registering with APPLaunch..."
  mkdir -p "$APPLAUNCH_DIR"
  cp "$INSTALL_DIR/flint.desktop" "$APPLAUNCH_DIR/flint.desktop"
fi

# ── done ─────────────────────────────────────────────────────────────────────

success "flint-py installed successfully."
echo
echo "  Run:    flint"
echo "  Update: curl -sSL https://raw.githubusercontent.com/flintdevices/flint-py/main/scripts/install.sh | sudo bash"
echo
