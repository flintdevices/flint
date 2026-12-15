---
name: i18n-sync
description: Use when a change adds, edits or removes user-visible text (screens, tools, help_text, labels, shell-tool YAML), when asked to sync or update translations or the locale catalogs, or when `make i18n-check` fails.
---

# i18n Sync

## Overview

flint translates with gettext and **English text as the key** (ADR-0042,
`docs/i18n.md`). A change to a screen can leave the catalogs behind in four
ways: a new string nobody wrapped, a changed English string whose translation
no longer matches, a deleted string left in the `.po` files, or a stale
`flint/locale/flint.pot`. `make i18n-check` (part of `make lint`) detects all
of them; this skill is how to fix them properly.

## Workflow

1. **Find what changed.**
   ```bash
   git diff origin/develop --name-only
   git status --short
   ```
   Look at changed `tools/**`, `pixie/**`, `flint/ui/**`, `flint/shell/**` files
   and `tools/**/*.yaml`. Include untracked (`??`) files from `git status` too:
   the diff command does not list new files that have not been staged.

2. **Wrap new or changed user-visible text** in each changed file
   (`from flint.core.i18n import tr, N_`; inside `pixie/` use `pixie.i18n`):
   - `label=tr("Scan")`, `title=tr("…")`, `module_name=tr("…")`
   - class attributes `name`, `category`, `help_text`: `N_("…")` (never `tr` at
     class level — the shell/`ToolScreen` translate when they read them)
   - action-bar labels and key-hint labels: wrap the label, never the key name
   - format strings keep placeholders in the msgid: `tr("Found {n} networks").format(n=n)`;
     never concatenate translated pieces; plurals use `ntr`, context uses `ptr`
   - do not translate ids, raw command output, or domain terms (deauth, PMKID, handshake)
   Add each fully migrated file to `flint/lint/i18n_migrated.txt`. Remove a
   file from it when the file is deleted.

3. **Update the catalogs.**
   ```bash
   make i18n-update
   ```
   This refreshes `flint.pot` and merges into every `flint/locale/<lang>/LC_MESSAGES/flint.po`:
   new messages arrive empty. Babel may mark a sufficiently similar changed
   message as `#, fuzzy` with the old text under `#|`; unrelated renames can
   arrive as a new empty message while the old entry is dropped.

4. **Translate, for each language directory present.**
   - Fill every new empty `msgstr` (and every `msgstr[n]` of a plural).
   - For each fuzzy entry compare the `#|` previous text with the new
      `msgid`, fix the translation if the meaning changed, then delete the
      `#, fuzzy` line (and the `#|` lines).
   - Inspect new and removed entries too: Babel's fuzzy matching is
     similarity-based, so a renamed string may arrive empty without a fuzzy
     link to its old translation.
   - Keep placeholders exactly (`{n}`); you may drop one, never invent one.
   - Action-bar labels must fit 48 px (about 6 characters); prefer a short
     word over truncation. `tests/test_action_bar_labels.py` measures them.
   - Only translate languages you can write confidently (pt_BR). For any
      other language leave new entries empty (English fallback) and say so in
      the PR; if the user asked for a machine translation, say that it needs
      native-speaker review.
   - Inspect active `.po` entries for remaining empty `msgstr` values,
     including plural forms, so you can identify untranslated messages.

5. **Verify.**
   ```bash
   make i18n-compile
   make i18n-check
   make i18n-status
   FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py tests/test_action_bar_labels.py -v
   ```
   `i18n-check` must exit 0. No fuzzy entries may remain: the gate fails on
   fuzzy translations. `i18n-status` reports coverage counts per language;
   inspect the `.po` files to identify any remaining untranslated messages,
   then report them rather than hiding them.

6. **Commit the catalogs separately** from the code change:
   `chore(i18n): sync catalogs`.

## Rules

- Never edit `flint.pot` by hand; always `make i18n-extract` / `i18n-update`.
- Never leave `#, fuzzy` entries: the gate fails and a fuzzy entry is not used at runtime.
- Never "fix" `i18n-check` by deleting catalog entries or by editing the check.
- `.mo` files are build artifacts (gitignored). Do not commit them.
- A changed English string invalidates its translation by design. If the
  change is only a typo fix that keeps the meaning, keep the old translation
  after reviewing the fuzzy entry when Babel finds a similar match. A larger
  rewrite may need a fresh translation because Babel does not link unrelated
  msgids.

## Common mistakes

| Mistake | Effect |
|---|---|
| `tr()` on a class attribute | text frozen at import time, language switch ignored |
| Translating then concatenating | word order breaks in other languages |
| Forgetting `i18n_migrated.txt` | guard never protects the file |
| Deleting a screen but not its list entry | `i18n-guard` fails: file listed but not found |
| Resolving fuzzy by only removing the flag | stale or wrong translation ships |
