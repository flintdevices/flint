# Release Notes & Changelog — Design Spec

**Date:** 2026-05-31  
**Status:** Approved

---

## Goal

Add a structured, bilingual (PT + EN) changelog workflow to flint so that:

- A `CHANGELOG.md` file lives in the repo and accumulates release notes per version
- A Claude Code skill (`/changelog VERSION=x.y.z`) generates the notes interactively, groups them by tool, and commits the result
- GitHub Releases automatically receive the release notes body extracted from `CHANGELOG.md`

---

## Scope

| In scope | Out of scope |
|---|---|
| `skills/changelog.md` — Claude Code skill | Automated LLM call in CI |
| `CHANGELOG.md` — cumulative file in repo root | Localization beyond PT+EN |
| `scripts/extract_changelog.sh` — CI extractor | GUI or web interface |
| `Makefile` `changelog` target | Semantic version validation |
| `.github/workflows/release.yml` update | Retroactive changelog for past releases |

---

## Developer Flow

```
1. make changelog VERSION=1.2.3
        │
        ▼ (opens Claude Code with /changelog skill)
2. Claude reads git log since last tag
3. Claude generates bilingual Markdown grouped by tool
4. Claude shows preview — dev confirms or edits
5. Claude injects block into CHANGELOG.md + commits
        │
        ▼
6. make release VERSION=1.2.3   (existing flow: bump pyproject.toml + tag)
7. git push origin main v1.2.3  (triggers CI)
        │
        ▼
8. CI: extract_changelog.sh 1.2.3 → release body
9. CI: softprops/action-gh-release with body_path + .deb artifact
```

---

## CHANGELOG.md Format

Follows [Keep a Changelog](https://keepachangelog.com/) structure, bilingual per entry.

```markdown
# Changelog

## [1.2.3] - 2026-05-31

### wifi
- **Novo:** Deauth attack tool com seleção de alvo por lista
- **New:** Deauth attack tool with target selection by list
- **Corrigido:** Monitor mode error no CYW43438
- **Fixed:** Monitor mode error on CYW43438

### net
- **Novo:** CCTV camera scanner portado do Raspyjack
- **New:** CCTV camera scanner ported from Raspyjack

### Sistema / System
- **Quebra de contrato:** `init()` agora recebe `ctx` tipado — tools precisam atualizar assinatura
- **Breaking:** `init()` now receives typed `ctx` — tools must update signature

---

## [0.0.1] - 2026-05-20

...
```

### Grouping rules

- Section name = commit scope (`feat(wifi):` → `### wifi`)
- Commits without a scope → `### Sistema / System`
- Breaking changes (`!` suffix or `BREAKING CHANGE` footer) appear first within their section
- Each entry: PT line immediately followed by EN line as a pair
- Commit types map to labels:

| Type | PT label | EN label |
|---|---|---|
| `feat` | **Novo:** | **New:** |
| `fix` | **Corrigido:** | **Fixed:** |
| `perf` | **Melhoria:** | **Improved:** |
| `refactor` | **Refatorado:** | **Refactored:** |
| `docs` | **Docs:** | **Docs:** |
| `chore` | *(omit)* | *(omit)* |
| breaking | **Quebra de contrato:** | **Breaking:** |

`chore` commits are omitted from release notes unless they are breaking.

---

## Skill: `changelog`

**Location:** `.claude/skills/changelog.md`  
**Invocation:** `/changelog VERSION=1.2.3`

### Skill behavior

1. **Read last tag:** `git describe --tags --abbrev=0` → `LAST_TAG`
2. **Read commits:** `git log <LAST_TAG>..HEAD --format="%H %s"` 
3. **Parse** each commit subject as `type(scope)!: description` (conventional commits)
4. **Group** by scope; unknown/missing scope → `Sistema / System`
5. **Generate** bilingual Markdown block following the format above
6. **Show preview** in terminal — full rendered block
7. **Confirm:** ask "Looks good? Confirm to save, or describe changes."
8. **On confirm:** inject block below `# Changelog` header in `CHANGELOG.md` (create file if absent)
9. **Commit:** `git add CHANGELOG.md && git commit -m "docs(changelog): add release notes for vVERSION"`

### Edge cases

- If no commits since last tag: inform dev, do not create an empty section
- If `CHANGELOG.md` does not exist: create it with `# Changelog` header before injecting
- If VERSION already exists in `CHANGELOG.md`: warn and ask before overwriting

---

## Script: `scripts/extract_changelog.sh`

Extracts the Markdown section for a given version from `CHANGELOG.md`.  
Used by CI — no external dependencies, pure `awk`.

```bash
#!/usr/bin/env bash
# Usage: scripts/extract_changelog.sh 1.2.3
VERSION="$1"
awk "/^## \[$VERSION\]/{found=1; next} found && /^## \[/{exit} found{print}" CHANGELOG.md
```

Returns exit code 1 and prints an error if the version section is not found.

---

## Makefile target

```makefile
changelog:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make changelog VERSION=1.2.3"; exit 1; }
	claude /changelog VERSION=$(VERSION)
```

---

## CI: `.github/workflows/release.yml` changes

Add two steps after the existing `Set version from tag` step:

```yaml
- name: Extract release notes
  run: |
    bash scripts/extract_changelog.sh ${{ env.VERSION }} > /tmp/release_notes.md
    if [ ! -s /tmp/release_notes.md ]; then
      echo "No release notes found for v${{ env.VERSION }}" > /tmp/release_notes.md
    fi

- name: Create GitHub Release and upload .deb
  uses: softprops/action-gh-release@v2
  with:
    body_path: /tmp/release_notes.md
    files: dist/flint_${{ env.VERSION }}_all.deb
```

The fallback message prevents the release from failing if notes are missing.

---

## Files touched

| File | Change |
|---|---|
| `.claude/skills/changelog.md` | New — skill definition |
| `CHANGELOG.md` | New — initialized empty, populated by skill |
| `scripts/extract_changelog.sh` | New — CI extractor |
| `Makefile` | Add `changelog` target |
| `.github/workflows/release.yml` | Add extract + body_path steps |
| `docs/releasing.md` | Update flow to include `make changelog` step |
