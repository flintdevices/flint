#!/usr/bin/env bash

set -euo pipefail

STAGE="${1:?Usage: deploy.sh <staging-root>}"
HELPERS_DIR=/usr/lib/flint/helpers
NEXMON_DIR=/usr/lib/flint/nexmon
HELPER_BUILD_DIR="$(mktemp -d /tmp/flint-deploy-helpers.XXXXXX)"

cleanup() {
    rm -rf "$HELPER_BUILD_DIR"
}
trap cleanup EXIT

if [ "$(id -u)" -ne 0 ]; then
    printf 'deploy.sh must run as root\n' >&2
    exit 1
fi

if ! command -v cc >/dev/null 2>&1; then
    printf 'C compiler not found; install build-essential before make deploy\n' >&2
    exit 1
fi

if ! command -v dpkg-query >/dev/null 2>&1 \
   || [ "$(dpkg-query -W -f='${db:Status-Status}' flint 2>/dev/null || true)" != installed ]; then
    printf 'flint package dependencies are not provisioned; install the arm64 .deb once before make deploy\n' >&2
    exit 1
fi

required_files=(
    "$STAGE/pyproject.toml"
    "$STAGE/flint.desktop"
    "$STAGE/packaging/flint.wrapper"
    "$STAGE/packaging/postinst"
    "$STAGE/packaging/codegotchi/hooks/codegotchi_hook.sh"
    "$STAGE/packaging/helpers/flint-nexmon-toggle.c"
    "$STAGE/nexmon/cyfmac43439-sdio.49-nexmon.bin"
    "$STAGE/nexmon/cyfmac43439-sdio.49-nexmon.clm_blob"
    "$STAGE/nexmon/nexutil"
    "$STAGE/share/images/flint.png"
)
for path in "${required_files[@]}"; do
    if [ ! -f "$path" ]; then
        printf 'required deploy file is missing: %s\n' "$path" >&2
        exit 1
    fi
done

helper_sources=("$STAGE"/packaging/helpers/*.c)
if [ "${#helper_sources[@]}" -ne 11 ]; then
    printf 'expected 11 C helpers, found %d\n' "${#helper_sources[@]}" >&2
    exit 1
fi
for source in "${helper_sources[@]}"; do
    if [ ! -f "$source" ]; then
        printf 'required helper source is missing: %s\n' "$source" >&2
        exit 1
    fi
    helper="${source##*/}"
    helper="${helper%.c}"
    cc -Wall -Wextra -O2 -static -o "$HELPER_BUILD_DIR/$helper" "$source"
done

install -d /opt/flint
for package in flint tools pixie; do
    install -d "/opt/flint/$package"
    rsync -a --delete "$STAGE/$package/" "/opt/flint/$package/"
done
install -o root -g root -m 0644 "$STAGE/pyproject.toml" /opt/flint/pyproject.toml
install -o root -g root -m 0644 "$STAGE/flint.desktop" /opt/flint/flint.desktop
install -d /opt/flint/share/images
install -o root -g root -m 0644 "$STAGE/share/images/flint.png" /opt/flint/share/images/flint.png

install -o root -g root -m 0755 "$STAGE/packaging/flint.wrapper" /usr/bin/flint
install -D -o root -g root -m 0644 \
    "$STAGE/flint.desktop" /usr/share/APPLaunch/applications/flint.desktop
install -D -o root -g root -m 0644 \
    "$STAGE/share/images/flint.png" /usr/share/APPLaunch/share/images/flint.png
install -D -o root -g root -m 0755 \
    "$STAGE/packaging/codegotchi/hooks/codegotchi_hook.sh" \
    /usr/share/flint/codegotchi/hooks/codegotchi_hook.sh

install -d "$NEXMON_DIR"
install -o root -g root -m 0644 \
    "$STAGE/nexmon/cyfmac43439-sdio.49-nexmon.bin" "$NEXMON_DIR/"
install -o root -g root -m 0644 \
    "$STAGE/nexmon/cyfmac43439-sdio.49-nexmon.clm_blob" "$NEXMON_DIR/"
install -o root -g root -m 0755 "$STAGE/nexmon/nexutil" "$NEXMON_DIR/nexutil"

install -d -o root -g root -m 0755 "$HELPERS_DIR"
rsync -a --delete --no-perms "$HELPER_BUILD_DIR/" "$HELPERS_DIR/"
chown root:root "$HELPERS_DIR" "$HELPERS_DIR"/*
chmod 0755 "$HELPERS_DIR"
chmod 0755 "$HELPERS_DIR"/*

bash "$STAGE/packaging/postinst"
rm -rf /opt/flint/build /opt/flint/*.egg-info
/opt/flint/.venv/bin/pip install --quiet --no-deps --force-reinstall /opt/flint
printf 'Runtime payload, %d helpers, and postinst installed successfully.\n' "${#helper_sources[@]}"
