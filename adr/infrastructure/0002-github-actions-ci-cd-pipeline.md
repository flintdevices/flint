# ADR-0002

Title: GitHub Actions as CI/CD and release pipeline
Status: Proposed
Category: Infrastructure
Tags: [ci, cd, github-actions, release, packaging]
Keywords: ci, cd, github actions, release, deb, r2, registry, workflow
Summary: All automation — lint/test/build gating, .deb packaging, GitHub Release creation,
  Cloudflare R2 distribution, and CardputerZero registry publishing — runs on GitHub Actions.
  The three workflows are intentionally decoupled: CI is reusable, Release triggers on tags,
  and Registry publishing triggers on Release completion.
Date: 2026-06-11

---

## Context

Flint needs automated gating on every PR and push, reproducible .deb builds for three
architectures (all/arm64/armhf), a GitHub Release with attached artifacts, secondary
distribution via Cloudflare R2, and a submission path into the CardputerZero package
registry. All of this must work without a self-hosted runner fleet.

## Decision

Use GitHub Actions with three purpose-scoped workflows:

1. **`ci.yml`** — lint (ruff + mypy) and test (pytest with `FLINT_MOCK_HAL=1`, headless SDL)
   on every push/PR to `main`/`develop`. Marked `workflow_call` so it can be reused.
   Build job produces a `.deb` artifact gated on lint+test passing.

2. **`release.yml`** — triggered on `v*.*.*` tags. Reuses `ci.yml`, then builds three `.deb`
   variants, creates a GitHub Release with extracted changelog notes, uploads artifacts to
   Cloudflare R2 via rclone, and dispatches a `release` repository-dispatch event to the
   landing-page repo for version-badge updates.

3. **`publish-cardputer-registry.yml`** — triggered on successful completion of the Release
   workflow. Clones the `flintdevices/cardputer-zero-packages` fork, syncs it with
   `CardputerZero/packages` upstream, creates a versioned branch with the arm64 .deb plus
   screenshots and metadata, and prints the PR URL for a human to open manually.

Secrets required: `REGISTRY_PAT` (registry fork push), `R2_ACCESS_KEY_ID`,
`R2_SECRET_ACCESS_KEY`, `R2_ENDPOINT`, `R2_BUCKET`, `LANDING_PAT`, `LANDING_REPO`.

## Consequences

- Every PR gets lint + test gating before merge; no hardware required.
- A single `git push origin main vX.Y.Z` triggers the full chain: CI → Release → R2 → registry branch.
- The registry PR remains manual (human opens the URL printed by the workflow) to satisfy
  CardputerZero's review policy and avoid automating external repo writes.
- Three .deb variants (all/arm64/armhf) increase build time by ~2x but allow direct
  install on both Pi and desktop without cross-compilation on the developer's machine.
- R2 distribution is independent of GitHub Release download quotas.
- `workflow_call` on `ci.yml` avoids duplicating the lint/test matrix in `release.yml`.
- Adding a new architecture requires changes in `release.yml` and `Makefile` only.

## Alternatives Considered

1. **Self-hosted runner on a Pi** — would allow real-hardware testing and native arm64 builds,
   but adds ops burden (runner maintenance, secrets exposure on a device). Rejected for now;
   revisit if cross-compiled .debs cause runtime issues.

2. **Single monolithic workflow** — simpler to read but couples CI gating to release concerns;
   makes it impossible to run CI on PRs without also triggering release steps. Rejected.

3. **External CI (CircleCI / Buildkite)** — no benefit over GitHub Actions for a GitHub-hosted
   repo; adds an external dependency and credential surface. Rejected.
