---
name: nexmon-release-sync
description: Use when asked to check for a new flintdevices/nexmon firmware release, update flint's pinned NEXMON_RELEASE_TAG, or sync/bump the nexmon version in this repo.
---

# Nexmon Release Sync

## Overview

flint fetches prebuilt CYW43439 monitor-mode firmware from GitHub releases of
`flintdevices/nexmon` (fork, branch `flint-cpz`) at `.deb` build time, instead
of vendoring binaries. The release tag is pinned in exactly one place —
`Makefile` — for reproducible builds (ADR-0033). This skill checks whether a
newer release exists, bumps the pin, and commits.

## The pin

`Makefile` (around line 314):

```makefile
NEXMON_RELEASE_TAG ?= cpz-7.95.49-619a2d22
```

This is the **only** place a version/tag needs to change. Other repo mentions
of `flintdevices/nexmon` (ADRs, HAL comments, `packaging/helpers/*.c`) just
point at the repo/branch, not at a specific release — do not touch those.

## Workflow

1. **Get the current pin:**
   ```bash
   grep -n '^NEXMON_RELEASE_TAG' Makefile
   ```

2. **Get the latest release tag:**
   ```bash
   gh release list --repo flintdevices/nexmon --limit 1
   ```
   The `Latest` row's tag (3rd column) is authoritative — releases aren't
   necessarily sorted by tag string, so don't assume lexical/semver order.

3. **Compare.** If the latest tag equals the pinned tag, stop and report
   "already up to date" — do not create an empty commit.

4. **If newer, verify the new release's asset names match what the Makefile
   target expects** before pinning to it (a release could, in principle, ship
   differently-named or missing assets):
   ```bash
   gh release view <new-tag> --repo flintdevices/nexmon --json assets \
     --jq '.assets[].name'
   ```
   Expected: `cyfmac43439-sdio.49-nexmon.bin`, `cyfmac43439-sdio.49-nexmon.clm_blob`, `nexutil`.
   If names differ, stop and report the mismatch instead of updating the pin —
   `fetch-nexmon-artifacts` hardcodes those filenames and would need a Makefile
   change too, not just the tag.

5. **Update the pin** with `Edit`, changing only the tag value on the
   `NEXMON_RELEASE_TAG ?=` line.

6. **Verify the new pin actually downloads:**
   ```bash
   make fetch-nexmon-artifacts
   ls -la dist/nexmon/
   ```

7. **Commit** (only the `Makefile` change; don't run `make test`/`make lint`
   for a one-line data bump unless something else is dirty):
   ```bash
   git add Makefile
   git commit -m "chore(wifi): bump nexmon firmware to <new-tag>"
   ```
   Follow the repo's commit convention (`type(scope): description`,
   `AGENTS.md`) and whatever attribution trailer the current session uses.

## Quick reference

| Step | Command |
|---|---|
| Current pin | `grep -n '^NEXMON_RELEASE_TAG' Makefile` |
| Latest release | `gh release list --repo flintdevices/nexmon --limit 1` |
| Asset names for a tag | `gh release view <tag> --repo flintdevices/nexmon --json assets --jq '.assets[].name'` |
| Verify download | `make fetch-nexmon-artifacts` |

## Common mistakes

- Editing an ADR or a HAL comment's `flintdevices/nexmon` mention expecting it
  to track the version — those are repo/branch pointers, not version pins.
- Assuming the most-recently-created release is newest by string-sorting tags
  — always trust `gh release list`'s `Latest` marker, not tag-name ordering.
- Committing a bump without running `make fetch-nexmon-artifacts` first —
  this is the only cheap way to confirm the new tag's assets are real and
  correctly named before flint's packaging depends on them.
- Creating a commit when the pin was already current — report "no update
  needed" instead.
