# Network Tools i18n Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Localize the six scoped network-tool UIs in pt_BR without changing their behavior.

**Architecture:** Keep gettext usage at the presentation boundary: `N_()` marks class metadata, while `tr()` translates displayed labels and messages. The existing i18n guard, catalog workflow, and width tests remain the enforcement mechanisms.

**Tech Stack:** Python, stdlib gettext wrapper in `flint.core.i18n`, Babel PO catalogs, pytest, Make.

**Spec:** `docs/superpowers/specs/2026-12-15-i18n-net-migration-design.md`

## Global Constraints

- Translate at the consumption site; mark class attributes with `N_()` rather than translating them at import time.
- Keep each `help_text` block as one msgid.
- Do not translate tool IDs, raw command output, protocol names, or domain terms.
- Never concatenate translated fragments; preserve placeholders in complete msgids.
- All action-bar labels must fit 48 px in pt_BR.
- Do not change tool behavior or the translation mechanism.

## Review Focus

- Conditional action-bar labels must remain discoverable as `tr()` calls and fit 48 px in both languages; verify with `tests/test_action_bar_labels.py`.
- Dynamic network/CLI values must remain untranslated while surrounding UI copy is translated; verify the i18n guard and catalog review.
- Every one of the six agreed files must be listed as migrated; pin this acceptance with a focused test.
- pt_BR must have no new empty or fuzzy active entries; verify with `make i18n-check`.
- Generated catalogs must exactly reflect the extracted source strings; verify with `make i18n-sync` and `make i18n-check`.

---

### Task 1: Migrate the six scoped tool modules

**Files:**
- Modify: `tools/net/payload_gen.py`
- Modify: `tools/net/packet_sniffer.py`
- Modify: `tools/net/cctv_scanner.py`
- Modify: `tools/net/anomaly_detector.py`
- Modify: `tools/net/dns_spoof.py`
- Modify: `tools/net/shell_tools/arp_scan.py`
- Modify: `flint/lint/i18n_migrated.txt`
- Test: `tests/test_i18n_migrated_files.py`

**Interfaces:**
- Consumes: `tr()` and `N_()` from `flint.core.i18n`.
- Produces: Six fully migrated modules registered in `i18n_migrated.txt`.

- [ ] **Step 1: Add a failing scope test** asserting all six exact paths above occur in the migrated-file list.
- [ ] **Step 2: Run the focused test** with `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_migrated_files.py -q`; it must fail because the six files are not yet all registered.
- [ ] **Step 3: Migrate user-visible source strings** in each module: import `tr`/`N_`, mark `name`, `category`, and whole `help_text` blocks with `N_()`, wrap displayed static text and dynamic format templates with `tr()`, and preserve raw output and protocol/domain terms.
- [ ] **Step 4: Add all six paths to `flint/lint/i18n_migrated.txt`** and keep unrelated files unchanged.
- [ ] **Step 5: Run the focused scope test and `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_action_bar_labels.py -q`**; both must pass.
- [ ] **Step 6: Run the i18n guard** (`.venv/bin/i18n-guard`); it must pass with no bare migrated UI literals.

### Task 2: Sync and translate pt_BR

**Files:**
- Modify: `flint/locale/flint.pot` (generated only)
- Modify: `flint/locale/pt_BR/LC_MESSAGES/flint.po`

**Interfaces:**
- Consumes: translatable strings extracted from the six modules in Task 1.
- Produces: current POT and complete, reviewed pt_BR entries.

- [ ] **Step 1: Run `make i18n-sync`** to extract and merge messages; review the reported untranslated and fuzzy entries.
- [ ] **Step 2: Translate every new/changed pt_BR entry**, keep tool/protocol/CLI terms in English where required, preserve placeholders, and remove fuzzy markers only after reviewing their old and new meanings.
- [ ] **Step 3: Check every new action-bar translation** against 48 px and shorten wording as needed.
- [ ] **Step 4: Run `make i18n-compile` and `make i18n-check`**; both must pass, with no untranslated new entries or fuzzy entries.
- [ ] **Step 5: Run `make i18n-status`** and inspect the reported coverage for unintended untranslated entries.

### Task 3: Full verification and commit

**Files:**
- Verify all files in Tasks 1–2 and the approved design/plan documents.

**Interfaces:**
- Consumes: completed migration and catalogs.
- Produces: verified changes committed on `develop`, without staging unrelated workspace files.

- [ ] **Step 1: Run `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py tests/test_action_bar_labels.py tests/test_i18n_migrated_files.py -v`**; all tests must pass.
- [ ] **Step 2: Run `make lint` and `make test`**; both must pass.
- [ ] **Step 3: Review `git diff --check`, `git status --short`, and the scoped diff**; confirm unrelated `docs/research/` files are untouched.
- [ ] **Step 4: Stage only the approved spec, this plan, six tool modules, migrated list, and generated/translated catalogs; commit on `develop`** with a message describing the network i18n migration.
