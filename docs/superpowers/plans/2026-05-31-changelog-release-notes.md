# Changelog & Release Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a bilingual (PT+EN) changelog workflow: a `/changelog` Claude Code skill generates release notes grouped by tool, saves to `CHANGELOG.md`, and CI injects the notes into GitHub Releases automatically.

**Architecture:** A Claude Code skill reads `git log` since the last tag, generates a bilingual Markdown block grouped by commit scope (tool), shows a preview for dev confirmation, then injects into `CHANGELOG.md` and commits. A shell script (`extract_changelog.sh`) lets CI pull the relevant version section without any LLM dependency. The release workflow gains two steps: extract notes and pass `body_path` to `softprops/action-gh-release`.

**Tech Stack:** Bash (awk, git), Makefile, GitHub Actions YAML, Claude Code skill Markdown

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `.claude/skills/changelog/SKILL.md` | Create | Skill definition — instructs Claude how to generate notes |
| `CHANGELOG.md` | Create | Cumulative release notes, Keep a Changelog format |
| `scripts/extract_changelog.sh` | Create | CI extractor — pure awk, no deps |
| `Makefile` | Modify (line 8 + after `release` target) | Add `changelog` target |
| `.github/workflows/release.yml` | Modify | Add extract + body_path steps |
| `docs/releasing.md` | Modify | Document the new `make changelog` step in the release flow |

---

## Task 1: Create `scripts/extract_changelog.sh`

**Files:**
- Create: `scripts/extract_changelog.sh`

- [ ] **Step 1: Write the script**

```bash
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
```

- [ ] **Step 2: Make it executable**

```bash
chmod +x scripts/extract_changelog.sh
```

- [ ] **Step 3: Create a minimal CHANGELOG.md to test against**

```bash
cat > /tmp/test_changelog.md << 'EOF'
# Changelog

## [1.2.3] - 2026-05-31

### wifi
- **Novo:** Deauth tool
- **New:** Deauth tool

---

## [0.0.1] - 2026-01-01

### Sistema / System
- **Novo:** Versão inicial
- **New:** Initial release
EOF
```

- [ ] **Step 4: Test extraction of an existing version**

```bash
CHANGELOG_PATH=/tmp/test_changelog.md awk "/^## \[1.2.3\]/{found=1; next} found && /^## \[/{exit} found{print}" /tmp/test_changelog.md
```

Expected output:
```
(blank line)
### wifi
- **Novo:** Deauth tool
- **New:** Deauth tool

---
```

- [ ] **Step 5: Test that missing version exits 1**

```bash
bash scripts/extract_changelog.sh 9.9.9 2>&1 || echo "exit: $?"
```

Expected: `[ERROR] No section found for version 9.9.9 in CHANGELOG.md` and `exit: 1`

> Note: for this test, temporarily copy `/tmp/test_changelog.md` to `CHANGELOG.md` or run from the repo root after Task 5 creates the real `CHANGELOG.md`.

- [ ] **Step 6: Commit**

```bash
git add scripts/extract_changelog.sh
git commit -m "feat(changelog): add CI changelog extractor script"
```

---

## Task 2: Create `CHANGELOG.md`

**Files:**
- Create: `CHANGELOG.md`

- [ ] **Step 1: Create the file**

```markdown
# Changelog

All notable changes to this project will be documented here.

Format: bilingual PT + EN, grouped by tool/scope.
See [docs/releasing.md](docs/releasing.md) for how to generate entries.

---
```

- [ ] **Step 2: Verify extract script works with the real file**

```bash
bash scripts/extract_changelog.sh 0.0.1 2>&1 || echo "exit $?"
```

Expected: `[ERROR] No section found for version 0.0.1 in CHANGELOG.md` — correct, file has no version sections yet.

- [ ] **Step 3: Commit**

```bash
git add CHANGELOG.md
git commit -m "docs(changelog): initialize CHANGELOG.md"
```

---

## Task 3: Create the `/changelog` Claude Code skill

**Files:**
- Create: `.claude/skills/changelog/SKILL.md`

- [ ] **Step 1: Create the skill directory**

```bash
mkdir -p .claude/skills/changelog
```

- [ ] **Step 2: Write the skill file**

```markdown
---
name: changelog
description: Generate bilingual (PT+EN) release notes from git commits since the last tag, grouped by tool scope. Inject into CHANGELOG.md and commit. Usage: /changelog VERSION=1.2.3
---

# Changelog Skill

Generate structured, bilingual release notes for a flint release.

## Invocation

This skill is called with `/changelog VERSION=x.y.z`.

Extract VERSION from the args string (e.g. `VERSION=1.2.3` → `1.2.3`).
If VERSION is missing, stop and tell the user: "Usage: /changelog VERSION=x.y.z"

## Step 1 — Find commits since last tag

Run:
```bash
git describe --tags --abbrev=0
```

Save the result as LAST_TAG (e.g. `v0.0.1`).

If the command fails (no tags exist), use the first commit:
```bash
git rev-list --max-parents=0 HEAD
```
And set LAST_TAG to that commit hash.

Then get commits:
```bash
git log <LAST_TAG>..HEAD --format="%s"
```

If there are zero commits, tell the user: "No commits found since <LAST_TAG>. Nothing to changelog." and stop.

## Step 2 — Parse commits

For each commit subject, parse as conventional commit:

Pattern: `type(scope)!: description` or `type(scope): description` or `type: description`

- `type` = feat | fix | perf | refactor | docs | chore | test | ci | build
- `scope` = optional, the tool/area (e.g. `wifi`, `net`, `bt`, `hal`, `ui`, `shell`)
- `!` after scope or type = breaking change
- Also check for `BREAKING CHANGE:` in the commit body (not available from --format="%s", so treat `!` as the only breaking signal from subject)

Extract:
- `commit_type`: the type
- `commit_scope`: scope or empty string
- `commit_desc`: description text after the colon
- `is_breaking`: true if `!` present before `:`

Omit commits where `commit_type` is `chore`, `test`, `ci`, or `build` **unless** `is_breaking` is true.

## Step 3 — Group by scope

Group the filtered commits by `commit_scope`.

- Commits with a scope go into a section named after that scope (e.g. `### wifi`)
- Commits without a scope go into `### Sistema / System`
- Within each section, breaking commits come first

## Step 4 — Map types to bilingual labels

| type | PT label | EN label |
|---|---|---|
| feat | **Novo:** | **New:** |
| fix | **Corrigido:** | **Fixed:** |
| perf | **Melhoria:** | **Improved:** |
| refactor | **Refatorado:** | **Refactored:** |
| docs | **Docs:** | **Docs:** |
| breaking (any type with !) | **Quebra de contrato:** | **Breaking:** |

For breaking commits, use the breaking label regardless of type.

## Step 5 — Generate the Markdown block

Format:

```
## [VERSION] - YYYY-MM-DD

### scope1
- **PT label:** descrição em português
- **EN label:** description in English

### scope2
- **PT label:** descrição em português
- **EN label:** description in English

### Sistema / System
- **PT label:** descrição em português
- **EN label:** description in English

---
```

- Use today's date for YYYY-MM-DD (use Bash tool: `date +%Y-%m-%d`)
- Each commit = two lines: PT first, EN second, as a bullet pair
- Translate the description: write the EN translation naturally, not just word-for-word
- Sort sections alphabetically, but always put `Sistema / System` last

## Step 6 — Show preview

Display the full generated block to the user and ask:

"Preview of release notes for v<VERSION>:

<block>

Looks good? Reply **yes** to save, or describe what to change."

Wait for user response. If they request changes, apply them and re-show. Repeat until confirmed.

## Step 7 — Inject into CHANGELOG.md

Read `CHANGELOG.md`.

**If the file does not exist:** create it with this content first:
```
# Changelog

All notable changes to this project will be documented here.

Format: bilingual PT + EN, grouped by tool/scope.
See [docs/releasing.md](docs/releasing.md) for how to generate entries.

---
```

**If VERSION already exists** (search for `## [VERSION]`):
Warn: "Section for v<VERSION> already exists in CHANGELOG.md. Replace it? (yes/no)"
If no: stop. If yes: remove the existing section first (from `## [VERSION]` to the next `## [` or end of file).

Inject the new block immediately after the `# Changelog` header line (and any subtitle/description lines), before the first existing `## [` section.

The result should be:
```
# Changelog

All notable changes...

---

## [NEW_VERSION] - date

...new content...

---

## [PREVIOUS_VERSION] - date

...old content...
```

## Step 8 — Commit

```bash
git add CHANGELOG.md
git commit -m "docs(changelog): add release notes for v<VERSION>"
```

Tell the user: "CHANGELOG.md updated and committed. Next: run `make release VERSION=<VERSION>` then `git push origin main v<VERSION>`."
```

- [ ] **Step 3: Verify the skill appears in Claude Code**

```bash
ls .claude/skills/changelog/SKILL.md
```

Expected: file exists.

- [ ] **Step 4: Commit**

```bash
git add .claude/skills/changelog/SKILL.md
git commit -m "feat(changelog): add /changelog Claude Code skill"
```

---

## Task 4: Add `changelog` target to Makefile

**Files:**
- Modify: `Makefile` (line 8 — `.PHONY` line, and after `release` target)

- [ ] **Step 1: Add `changelog` to .PHONY**

Find line 8:
```makefile
.PHONY: setup run run-real test lint clean deploy deb release check-tools
```

Change to:
```makefile
.PHONY: setup run run-real test lint clean deploy deb release changelog check-tools
```

- [ ] **Step 2: Add the target after the `release` target**

Read the Makefile to find where the `release` target ends (around line 79). Add after it:

```makefile
changelog:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make changelog VERSION=1.2.3"; exit 1; }
	claude /changelog VERSION=$(VERSION)
```

> Use a real tab character for indentation (Makefile requirement), not spaces.

- [ ] **Step 3: Verify the target is recognized**

```bash
make changelog 2>&1 | head -3
```

Expected: `[ERROR] Usage: make changelog VERSION=1.2.3`

- [ ] **Step 4: Commit**

```bash
git add Makefile
git commit -m "feat(changelog): add make changelog target"
```

---

## Task 5: Update `.github/workflows/release.yml`

**Files:**
- Modify: `.github/workflows/release.yml`

- [ ] **Step 1: Read the current file**

Current content:
```yaml
name: Release

on:
  push:
    tags:
      - 'v*.*.*'

jobs:
  build-deb:
    runs-on: ubuntu-latest
    permissions:
      contents: write

    steps:
      - uses: actions/checkout@v4

      - name: Set version from tag
        run: echo "VERSION=${GITHUB_REF_NAME#v}" >> $GITHUB_ENV

      - name: Install dpkg
        run: sudo apt-get install -y dpkg

      - name: Build .deb
        run: make deb DEB_VERSION=${{ env.VERSION }}

      - name: Create GitHub Release and upload .deb
        uses: softprops/action-gh-release@v2
        with:
          files: dist/flint_${{ env.VERSION }}_all.deb
```

- [ ] **Step 2: Add the extract step and update the release step**

Replace the file with:
```yaml
name: Release

on:
  push:
    tags:
      - 'v*.*.*'

jobs:
  build-deb:
    runs-on: ubuntu-latest
    permissions:
      contents: write

    steps:
      - uses: actions/checkout@v4

      - name: Set version from tag
        run: echo "VERSION=${GITHUB_REF_NAME#v}" >> $GITHUB_ENV

      - name: Extract release notes
        run: |
          bash scripts/extract_changelog.sh ${{ env.VERSION }} > /tmp/release_notes.md || true
          if [ ! -s /tmp/release_notes.md ]; then
            echo "No release notes found for v${{ env.VERSION }}" > /tmp/release_notes.md
          fi

      - name: Install dpkg
        run: sudo apt-get install -y dpkg

      - name: Build .deb
        run: make deb DEB_VERSION=${{ env.VERSION }}

      - name: Create GitHub Release and upload .deb
        uses: softprops/action-gh-release@v2
        with:
          body_path: /tmp/release_notes.md
          files: dist/flint_${{ env.VERSION }}_all.deb
```

- [ ] **Step 3: Validate YAML syntax**

```bash
python3 -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml'))" && echo "YAML valid"
```

Expected: `YAML valid`

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/release.yml
git commit -m "feat(changelog): inject release notes body into GitHub Release"
```

---

## Task 6: Update `docs/releasing.md`

**Files:**
- Modify: `docs/releasing.md`

- [ ] **Step 1: Read the current file to find the right insertion point**

The current flow has steps 1–4. Step 2 is `make release VERSION=1.2.3`. We need to insert a new step 2 (generate changelog) before the existing step 2 (now step 3).

- [ ] **Step 2: Insert the new step**

Find the section:
```markdown
### 2. Bump version, commit, and tag

```bash
make release VERSION=1.2.3
```
```

Change the heading of the existing step to `### 3.` and insert before it:

```markdown
### 2. Generate release notes

```bash
make changelog VERSION=1.2.3
```

This opens Claude Code with the `/changelog` skill, which:
1. Reads commits since the last tag
2. Generates bilingual (PT+EN) release notes grouped by tool
3. Shows a preview for you to confirm or edit
4. Injects the block into `CHANGELOG.md` and creates a commit

Review the generated `CHANGELOG.md` entry before proceeding.

```

Also renumber the remaining headings: `### 3.` → `### 3.`, `### 4.` → `### 4.` (GitHub Actions step), keeping all existing content intact.

- [ ] **Step 3: Verify the file renders correctly (spot check)**

```bash
grep "^### " docs/releasing.md
```

Expected output (4 numbered headings in order):
```
### 1. Make sure main is clean and tests pass
### 2. Generate release notes
### 3. Bump version, commit, and tag
### 4. Push
```

- [ ] **Step 4: Commit**

```bash
git add docs/releasing.md
git commit -m "docs(releasing): document make changelog step in release flow"
```

---

## Task 7: End-to-end smoke test

- [ ] **Step 1: Verify all new files exist**

```bash
ls .claude/skills/changelog/SKILL.md \
   CHANGELOG.md \
   scripts/extract_changelog.sh \
&& echo "all files present"
```

Expected: `all files present`

- [ ] **Step 2: Verify Makefile target error message**

```bash
make changelog 2>&1
```

Expected: `[ERROR] Usage: make changelog VERSION=1.2.3`

- [ ] **Step 3: Verify YAML is valid**

```bash
python3 -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml'))" && echo "YAML valid"
```

Expected: `YAML valid`

- [ ] **Step 4: Verify extract script fails gracefully on missing version**

```bash
bash scripts/extract_changelog.sh 9.9.9 2>&1; echo "exit: $?"
```

Expected:
```
[ERROR] No section found for version 9.9.9 in CHANGELOG.md
exit: 1
```

- [ ] **Step 5: Manually add a test entry and verify extraction**

```bash
cat >> /tmp/test_entry.md << 'EOF'

## [0.0.1] - 2026-05-31

### Sistema / System
- **Novo:** Versão inicial do flint
- **New:** Initial flint release

---
EOF

# Append to CHANGELOG.md temporarily
cat /tmp/test_entry.md >> CHANGELOG.md
bash scripts/extract_changelog.sh 0.0.1
```

Expected: prints the `### Sistema / System` section content.

- [ ] **Step 6: Revert the test entry**

```bash
git checkout CHANGELOG.md
```

- [ ] **Step 7: Run existing tests to confirm nothing broke**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -10
```

Expected: all tests pass (or same failures as before this plan — check `git stash` baseline if needed).

- [ ] **Step 8: Final commit check**

```bash
git log --oneline -6
```

Expected: 5–6 recent commits from this plan visible, all with conventional commit messages.
