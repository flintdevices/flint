# Small Tool Categories i18n Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate the approved small runtime tool categories to `tr()` / `N_()` and add complete pt_BR catalog entries.

**Architecture:** Keep translation at existing consumption sites using ADR-0042. Change only visible strings in runtime tools and BLE shell-tool YAML metadata; do not modify tool behavior, developer utilities, or JS examples.

**Tech Stack:** Python gettext/Babel, YAML extraction, pytest, Ruff, mypy, project lint/test targets.

**Spec:** `docs/superpowers/specs/2026-12-16-i18n-small-categories-design.md`

## Global Constraints

- Tool `name`, `category`, and `help_text` use `N_()`; screen strings use `tr()`.
- Do not translate tool IDs, raw command output, protocols, or CLI/domain terms.
- Treat `help_text` as one message per block and preserve key names.
- Action-bar labels must fit 48 px in pt_BR.
- Do not change runtime behavior or operation/target selection.
- `make lint`, `make test`, and `make i18n-check` must pass.

## Review Focus

- New or changed strings missing from pt_BR or left fuzzy — verify with `make i18n-check`.
- Translated action labels exceeding 48 px — verify with `tests/test_action_bar_labels.py`.
- Missing glyphs in the pt_BR catalog — verify with `tests/test_i18n_width.py`.
- Changed placeholders or malformed catalog entries — verify with `make i18n-check`.
- Help controls/domain terms translated or UI behavior altered — inspect help blocks and review the diff; this work must contain no logic changes.

---

### Task 1: Migrate games, GPS, JS runner, dummy, and companion screens

**Files:**
- Modify: `tools/games/pong.py`
- Modify: `tools/games/snake.py`
- Modify: `tools/games/tetris.py`
- Modify: `tools/gps/gps_info.py`
- Modify: `tools/gps/gps_settings.py`
- Modify: `tools/js/js_runner.py`
- Modify: `tools/dummy/dummy.py`
- Modify: `tools/companion/codegotchi.py`
- Modify: `flint/lint/i18n_migrated.txt`

**Interfaces:**
- Consumes: `tr()` and `N_()` from `flint.core.i18n`.
- Produces: Runtime UI strings wrapped for extraction and all eight Python files listed as migrated.

- [ ] **Step 1: Wrap user-visible tool metadata and screen strings**

Use `N_()` for class metadata and complete help blocks. Use `tr()` for rendered labels, hints, prompts, and status text. Keep gameplay, GPS data, JS output, and other runtime values unchanged.

- [ ] **Step 2: Add the eight Python files to `flint/lint/i18n_migrated.txt`**

Keep the list sorted consistently with its existing path order.

- [ ] **Step 3: Run the migrated-file guard**

Run: `.venv/bin/python -m flint.lint.i18n_guard`
Expected: exit 0.

### Task 2: Migrate LoRa, BLE, Bluetooth, and BLE shell-tool metadata

**Files:**
- Modify: `tools/lora/lora_radio.py`
- Modify: `tools/lora/lora_settings.py`
- Modify: `tools/ble/ble_spam.py`
- Modify: `tools/ble/findmy_beacon.py`
- Modify: `tools/ble/shell_tools/bleah.py`
- Modify: `tools/ble/shell_tools/bluetoothctl.py`
- Modify: `tools/ble/shell_tools/btmon.py`
- Modify: `tools/ble/shell_tools/gatttool.py`
- Modify: `tools/ble/shell_tools/ubertooth.py`
- Modify: `tools/bluetooth/ble_scan.py`
- Modify: `tools/ble/shell_tools/bleah.yaml`
- Modify: `tools/ble/shell_tools/bluetoothctl.yaml`
- Modify: `tools/ble/shell_tools/btmon.yaml`
- Modify: `tools/ble/shell_tools/gatttool.yaml`
- Modify: `tools/ble/shell_tools/ubertooth.yaml`
- Modify: `tools/bluetooth/ble_scan.yaml`
- Modify: `flint/lint/i18n_migrated.txt`

**Interfaces:**
- Consumes: `tr()` and `N_()` from `flint.core.i18n`; existing YAML string extraction in `flint.lint.i18n_extract`.
- Produces: Runtime UI strings wrapped for extraction, visible YAML metadata included in the catalog, and all ten Python files listed as migrated.

- [ ] **Step 1: Wrap user-visible Python strings**

Use `N_()` for tool metadata/help and `tr()` for visible labels, hints, and status text. Leave raw command output and protocol/CLI terms unchanged; do not alter radio or BLE operations.

- [ ] **Step 2: Review BLE shell-tool YAML screen fields**

Keep binary, flags, choices, defaults, and argument construction unchanged. Confirm only visible `name`, `category`, parameter `label`, and `description` values are intended catalog entries.

- [ ] **Step 3: Add the ten Python files to `flint/lint/i18n_migrated.txt`**

- [ ] **Step 4: Run the migrated-file guard**

Run: `.venv/bin/python -m flint.lint.i18n_guard`
Expected: exit 0.

### Task 3: Sync pt_BR catalog and run verification

**Files:**
- Modify: `flint/locale/flint.pot`
- Modify: `flint/locale/pt_BR/LC_MESSAGES/flint.po`

**Interfaces:**
- Consumes: Messages extracted from Tasks 1 and 2.
- Produces: A current template and complete, reviewed pt_BR translations with no fuzzy entries.

- [ ] **Step 1: Extract and merge messages**

Run: `make i18n-sync`
Expected: the template and pt_BR catalog include all migrated tool and YAML strings.

- [ ] **Step 2: Translate and review every new/fuzzy pt_BR entry**

Translate user-facing text naturally, keep technical terms and key names as specified, preserve placeholders, and remove fuzzy markers only after reviewing their prior translations. Keep each action-bar label within 48 px.

- [ ] **Step 3: Verify i18n and width checks**

Run: `make i18n-check`
Expected: exit 0 with no empty new entries, stale messages, placeholder errors, or fuzzy entries.

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py tests/test_i18n_width.py tests/test_action_bar_labels.py -v`
Expected: all tests pass.

- [ ] **Step 4: Run repository gates**

Run: `make lint && make test`
Expected: both targets pass.

- [ ] **Step 5: Review and commit only this issue's files on `develop`**

Confirm the diff contains no behavior changes and no unrelated files. Stage the design/plan docs and migration files explicitly, then commit with a message such as `feat(i18n): migrate small tool categories`.
