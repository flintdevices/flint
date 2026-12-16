# System Tools i18n Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete issue #196 by migrating all remaining `tools/system/` tool UI to gettext with pt_BR translations.

**Architecture:** Keep the existing gettext mechanism and translate only at tool display call sites. Preserve File Manager action semantics by mapping displayed translated labels back to stable internal action names. Settings is already migrated and remains unchanged.

**Tech Stack:** Python, stdlib `gettext` wrappers in `flint.core.i18n`, Babel catalogs, pytest, Ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-12-15-system-tools-i18n-design.md`

## Global Constraints

- Follow ADR-0042: class attributes use `N_()` and strings are translated at consumption with `tr()`.
- Preserve tool IDs, raw command output, dynamic file/device data, and technical terms that should remain in English.
- Keep each action-bar label within 48 px in pt_BR.
- Do not alter `tools/system/settings.py` or introduce a shared-widget/API refactor.
- Leave the pre-existing untracked `docs/research/` directory untouched.
- Stage and commit only files for this issue; the checked-out branch is `develop`.

## Review Focus

- A translated File Manager menu label must still dispatch its intended action — cover with a regression test for the localized label-to-action mapping.
- File Manager actions must preserve the correct directory/file menu variants — retain the existing action lists and run the File Manager tests.
- pt_BR may introduce action-bar overflow — run `tests/test_action_bar_labels.py` against every catalog.
- Help text must remain one complete gettext message with aligned key names — inspect the extracted catalog entries and run `make i18n-check`.
- User-visible fixed strings must not be missed in large render methods — manually review each migrated file and run the migrated-file and catalog gates.

---

### Task 1: Migrate File Manager without changing action behavior

**Files:**
- Modify: `tools/system/file_manager.py`
- Test: `tests/test_file_manager_i18n.py`

**Interfaces:**
- Consumes: `tr(text: str) -> str` from `flint.core.i18n`.
- Produces: localized menu labels mapped back to the existing stable action names consumed by `_dispatch_action`.

- [ ] **Step 1: Write a failing regression test**

Add a test that patches `tr()` so `"New Folder"` displays as `"Nova pasta"`, creates a directory action menu, selects `"Nova pasta"`, and asserts `_dispatch_action` receives the stable `"New Folder"` action. Keep the existing directory/file menu variants unchanged.

- [ ] **Step 2: Run the test and confirm it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_file_manager_i18n.py -q`

Expected: FAIL because the selected localized label is not currently mapped to the internal action name.

- [ ] **Step 3: Implement the translation and mapping**

Import `tr` and `N_`; mark `name`, `category`, and the complete `help_text` block. Translate fixed labels/messages at their use sites, including browser titles, action menu labels, confirmation and editor UI. Keep raw filesystem errors and dynamic names/data as-is. Maintain a display-label-to-action mapping for `ContextMenu` selections, and add `tools/system/file_manager.py` to `flint/lint/i18n_migrated.txt`.

- [ ] **Step 4: Run the test and relevant existing tests**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_file_manager_i18n.py tests/test_file_manager.py -q`

Expected: PASS; existing File Manager behavior remains intact.

### Task 2: Migrate About, Home, Sys Monitor, and Web Server

**Files:**
- Modify: `tools/system/about.py`
- Modify: `tools/system/home.py`
- Modify: `tools/system/sysmon.py`
- Modify: `tools/system/web_server_tool.py`
- Test: `tests/test_web_server_tool.py`

**Interfaces:**
- Consumes: `tr()` and `N_()` from `flint.core.i18n`.
- Produces: translated fixed UI strings while preserving dynamic values and operational behavior.

- [ ] **Step 1: Write a failing regression test for localized autostart values**

Patch the Web Server tool translator to return `"DESLIGADO"`/`"LIGADO"` for `"OFF"`/`"ON"`, toggle autostart to the latter, and assert the stored preference is `"1"`.

- [ ] **Step 2: Run the test and confirm it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_web_server_tool.py::test_translated_autostart_values_still_persist -q`

Expected: FAIL because the tool currently exposes fixed English choice values.

- [ ] **Step 3: Migrate class attributes**

Use `N_()` for each tool's `name`, `category`, and complete `help_text` block.

- [ ] **Step 4: Migrate screen strings**

Use `tr()` for fixed labels, headings, statuses, empty states, hints, and action-bar labels at their display sites. For Home's randomly selected fallback message, translate at render time so a language change is reflected without changing its selection behavior. Leave Web Server CLI output and dynamic error/command data unchanged.

- [ ] **Step 5: Add migrated files and inspect the diff**

Add `tools/system/about.py`, `tools/system/home.py`, `tools/system/sysmon.py`, and `tools/system/web_server_tool.py` to `flint/lint/i18n_migrated.txt`. Manually review every fixed user-visible string in the five migrated tools; leave `settings.py` unchanged.

### Task 3: Synchronize pt_BR catalog and validate translations

**Files:**
- Modify: `flint/lint/i18n_migrated.txt`
- Modify: generated `flint/locale/flint.pot`
- Modify: `flint/locale/pt_BR/LC_MESSAGES/flint.po`

- [ ] **Step 1: Extract and merge messages**

Run: `make i18n-sync`

Expected: the template and pt_BR catalog include the new wrapped strings, and the command reports entries needing translation.

- [ ] **Step 2: Translate and review catalog entries**

Translate every new pt_BR entry. Keep intentional English technical terms as identical `msgstr`; preserve placeholders; review and resolve every fuzzy entry instead of leaving fuzzy markers. Keep translated action-bar labels within 48 px.

- [ ] **Step 3: Compile and run i18n gates**

Run: `make i18n-compile && make i18n-check && make i18n-status`

Expected: all commands pass; no fuzzy/new untranslated entries remain for pt_BR.

- [ ] **Step 4: Run focused translation tests**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py tests/test_action_bar_labels.py tests/test_i18n_guard.py tests/test_file_manager_i18n.py -v`

Expected: all tests pass, including the 48 px checks for every catalog.

### Task 4: Full verification and scoped commit

**Files:**
- Verify all changes from Tasks 1–3 and the approved design/plan docs.

- [ ] **Step 1: Run required repository gates**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy make lint && SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy make test`

Expected: both commands pass.

- [ ] **Step 2: Review status and stage only issue files**

Run `git status --short`, inspect the final diff, and stage only the approved design/plan docs, the five migrated tool files, the migration list, tests, and generated/translated catalog files. Do not stage `docs/research/` or unrelated commits.

- [ ] **Step 3: Commit the issue**

Run: `git commit -m "feat(i18n): migrate system tools to pt_BR"`

Expected: one scoped commit on `develop`, with the affected tools identified in the final report for on-device testing.
