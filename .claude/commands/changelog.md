Generate user-friendly English release notes for a flint release.

The goal is release notes a **user** can read and understand — what changed and why it matters to them — NOT a raw commit-by-commit dump. Commits are your source material; you must summarize and rewrite them, never paste them verbatim.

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

Then get commits with their bodies (the body often explains the user-facing intent):
```bash
git log <LAST_TAG>..HEAD --format="%s%n%b%n---END---"
```

If there are zero commits, tell the user: "No commits found since <LAST_TAG>. Nothing to changelog." and stop.

## Step 2 — Parse commits

For each commit subject, parse as conventional commit:

Pattern: `type(scope)!: description` or `type(scope): description` or `type: description`

- `type` = feat | fix | perf | refactor | docs | chore | test | ci | build
- `scope` = optional, the tool/area (e.g. `wifi`, `net`, `bt`, `hal`, `ui`, `shell`, `web`)
- `!` after scope or type = breaking change

Extract for each commit:
- `commit_type`: the type
- `commit_scope`: scope or empty string
- `commit_desc`: description text after the colon
- `commit_body`: any body lines (used to understand intent)
- `is_breaking`: true if `!` present before `:`

Omit commits where `commit_type` is `chore`, `test`, `ci`, or `build` **unless** `is_breaking` is true.

## Step 3 — Group by scope, then SYNTHESIZE into features

Group the filtered commits by `commit_scope`:
- Commits with a scope go into a section named after that scope (e.g. `### Wi-Fi`, `### Web`)
- Commits without a scope go into `### General`

**This is the most important step. Do NOT emit one bullet per commit.**

Within each section, look at all the commits together and merge them into a small number of **user-facing feature bullets**. Several commits that build up one capability become ONE bullet describing the capability.

Rules for synthesis:
- If 3 commits add "auth middleware", "AuthManager with PBKDF2", and "login.html", that is **one** feature: "Password-protected web access with login screen and session handling."
- Drop pure-internal refactors and plumbing (e.g. "split index.html into app.css/app.js", "implement shared runtime state") unless they change something the user notices. Internal-only churn does not belong in user-facing notes.
- A section should usually have 1–4 bullets, not 10. If you have more, you are still listing commits instead of summarizing features.

## Step 4 — Write each bullet in user-friendly language

Each bullet must read like a product release note, not a git log line.

Format each bullet as: `- **Label:** <plain-language description of what the user can now do>`

Labels:

| Situation | label |
|---|---|
| new capability / feature | **New:** |
| bug fix the user would notice | **Fixed:** |
| performance or UX improvement | **Improved:** |
| breaking change | **Breaking:** |
| documentation only | **Docs:** |

Writing rules — apply ALL of these:
- Start from the user's point of view: "You can now…", "Adds a…", "Fixes…". Describe the *outcome*, not the implementation.
- **Strip jargon and internal names.** No class names (`AuthManager`, `FocusRing`), no file names (`index.html`), no internal identifiers (`/api/sysinfo`, `PBKDF2`, `xterm.js`) — unless the name IS the user-facing feature.
- Rewrite, don't copy. The commit subject "implement shared runtime state for web server and enhance web server tool with autostart functionality" becomes: "The web server can now start automatically on boot."
- One sentence per bullet. Plain English. No trailing period is fine but be consistent.
- If a fix or feature only matters to developers, drop it.

### Before / after examples

| Raw commits | User-friendly bullet |
|---|---|
| `feat(web): add auth middleware`, `feat(web): add AuthManager with PBKDF2 credentials`, `feat(web): add login.html` | **New:** Password-protected web interface with a login screen and session timeouts |
| `feat(web): add FILES tab with full file manager`, `feat(web): add download/delete/rename/mkdir/upload endpoints`, `feat(web): add file API module` | **New:** Browse, upload, download, rename and delete files from the web interface |
| `feat(web): add browser terminal via xterm.js + PTY WebSocket` | **New:** Full terminal access from your browser |
| `fix(evil_portal): prevent multiple portal instances and improve error handling for HTTP server` | **Fixed:** Evil Portal no longer fails when started more than once |

## Step 5 — Generate the Markdown block

Format:

```
## [VERSION] - YYYY-MM-DD

### Section1
- **Label:** User-friendly description

### Section2
- **Label:** User-friendly description

### General
- **Label:** User-friendly description

---
```

- Use today's date for YYYY-MM-DD (use Bash tool: `date +%Y-%m-%d`)
- Use readable section titles: capitalize and expand scopes (`wifi` → `Wi-Fi`, `bt` → `Bluetooth`, `web` → `Web`, `ui` → `Interface`). Keep proper tool names as-is.
- Within a section, put **Breaking:** bullets first.
- Sort sections alphabetically, but always put `General` last.
- If after synthesis a section has nothing user-facing, omit it entirely.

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

All notable changes to this project are documented here, written for the people who use flint.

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
