#!/usr/bin/env bash
# Usage: scripts/extract_changelog.sh 1.2.3
# Prints the Markdown section for VERSION from CHANGELOG.md.
# Exits 1 if section not found.
set -euo pipefail

VERSION="${1:-}"
if [[ -z "$VERSION" ]]; then
  echo "[ERROR] Usage: $0 <version>" >&2
  exit 1
fi

OUTPUT=$(awk "/^## \[$VERSION\]/{found=1; next} found && /^## \[/{exit} found{print}" CHANGELOG.md 2>/dev/null || true)

if [[ -z "$OUTPUT" ]]; then
  echo "[ERROR] No section found for version $VERSION in CHANGELOG.md" >&2
  exit 1
fi

echo "$OUTPUT"
