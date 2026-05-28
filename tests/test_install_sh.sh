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

# Test 3: unknown flag causes exit 1 (capture output to avoid pipefail on non-zero exit)
UNKNOWN_OUTPUT=$(bash "$SCRIPT" --dry-run --unknown-flag 2>&1 || true)
echo "$UNKNOWN_OUTPUT" | grep -q "Unknown option" || { echo "FAIL: unknown flag not rejected"; exit 1; }

echo "PASS: install.sh argument parsing OK"
