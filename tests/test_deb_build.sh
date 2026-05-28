#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
make deb DEB_VERSION=0.0.0-test
DEB=dist/flint_0.0.0-test_all.deb
[ -f "$DEB" ] || { echo "FAIL: $DEB not found"; exit 1; }
# Verify contents (capture first to avoid broken-pipe under pipefail)
CONTENTS=$(dpkg-deb --contents "$DEB" 2>/dev/null || true)
echo "$CONTENTS" | grep -q "opt/flint/pyproject.toml"  || { echo "FAIL: pyproject.toml missing"; exit 1; }
echo "$CONTENTS" | grep -q "usr/local/bin/flint"       || { echo "FAIL: wrapper missing"; exit 1; }
dpkg-deb --field "$DEB" Version | grep -q "0.0.0-test" || { echo "FAIL: version mismatch"; exit 1; }
echo "PASS: .deb build OK"
