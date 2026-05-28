#!/bin/bash
set -e

INSTALL_DIR=/usr/share/flint
DESKTOP_DIR=/usr/share/APPLaunch/applications

echo "Installing flint-py to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
rsync -av --exclude='.git' --exclude='.venv' --exclude='__pycache__' \
  "$(dirname "$0")/.." "$INSTALL_DIR/"

echo "Installing Python dependencies..."
pip3 install -e "$INSTALL_DIR/.[dev]"

echo "Registering with APPLaunch..."
mkdir -p "$DESKTOP_DIR"
cp "$INSTALL_DIR/flint.desktop" "$DESKTOP_DIR/flint.desktop"
chmod +x "$INSTALL_DIR/run.sh"

echo "Installation complete. Launch flint from APPLaunch."
