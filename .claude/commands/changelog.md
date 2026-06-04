Generate structured English release notes for a flint release.

## Invocation

This command is called with `/changelog VERSION=x.y.z` or `/changelog VERSION=x.y.z --write`.

Extract VERSION from the args string (e.g. `VERSION=1.2.3` → `1.2.3`).
If VERSION is missing, stop and tell the user: "Usage: /changelog VERSION=x.y.z"

Extract the `--write` flag: if `--write` is present in the args string, set `auto_write=true`; otherwise `auto_write=false`.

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

Extract:
- `commit_type`: the type
- `commit_scope`: scope or empty string
- `commit_desc`: description text after the colon
- `is_breaking`: true if `!` present before `:`

Omit commits where `commit_type` is `chore`, `test`, `ci`, or `build` **unless** `is_breaking` is true.

## Step 3 — Group by scope

Group the filtered commits by `commit_scope`.

- Commits with a scope go into a section named after that scope (e.g. `### wifi`)
- Commits without a scope go into `### System`
- Within each section, breaking commits come first

## Step 4 — Map types to labels

| type | label |
|---|---|
| feat | **New:** |
| fix | **Fixed:** |
| perf | **Improved:** |
| refactor | **Refactored:** |
| docs | **Docs:** |
| breaking (any type with !) | **Breaking:** |

For breaking commits, use the breaking label regardless of type.

## Step 5 — Generate the Markdown block

Format:

```
## [VERSION] - YYYY-MM-DD

### scope1
- **Label:** Description in English

### scope2
- **Label:** Description in English

### System
- **Label:** Description in English

---
```

- Use today's date for YYYY-MM-DD (use Bash tool: `date +%Y-%m-%d`)
- Each commit = one bullet in English
- Sort sections alphabetically, but always put `System` last

## Step 6 — Show preview or auto-write

If `auto_write=true`:
- Print the generated block to stdout (no prompt, no wait).
- Proceed directly to Step 7.

If `auto_write=false`:
- Display the full generated block and ask:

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

Format: English only, grouped by tool/scope.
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
