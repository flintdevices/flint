# System tools i18n migration — design

## Intent

Complete issue #196 by translating the remaining user-facing UI in
`tools/system/` into Brazilian Portuguese. The Language selector and pt_BR
catalog are already present, so the issue's recorded blocker is no longer
blocking this work.

## Goals

- Migrate the remaining five tools: About, Home, File Manager, Sys Monitor, and
  Web Server. Settings is already migrated.
- Mark class-level user-facing strings with `N_()` and translate strings at
  their display sites with `tr()`.
- Add the migrated files to `flint/lint/i18n_migrated.txt`.
- Update and translate the pt_BR catalog, review fuzzy entries, and keep every
  action-bar label within its 48 px slot.
- Preserve existing tool behavior and action-key mappings.

## Non-goals

- Change the i18n mechanism, tool contract, pixie widgets, or Settings.
- Translate tool IDs, raw command output, dynamic file/device data, or
  technical terms that should remain in English.
- Add functionality or perform real-device visual testing.

## Constraints

- Follow ADR-0042 and `docs/i18n.md`: gettext English msgids, `N_()` for
  class attributes, `tr()` at consumption, whole-block `help_text` messages.
- Keep user changes in the existing untracked `docs/research/` directory
  untouched.
- The branch is `develop` and already contains unrelated commits; stage and
  commit only files belonging to this issue.

## Approaches

1. **Translate at the five tool call sites (selected).** Reuse the current
   `tr()`/`N_()` mechanism. In File Manager, keep action dispatch stable by
   mapping translated menu labels to internal action identifiers. This is the
   smallest approach that satisfies the issue without behavior changes.
2. **Add localized-label/ID support to shared widgets.** This is more reusable
   in theory, but expands the change into pixie and is unnecessary for the
   current consumers.

## Implementation calls

- `tools/system/settings.py` remains unchanged because it is already migrated.
- Keep dynamic values and raw error/command output as data; translate fixed UI
  labels and explanatory messages around them.
- Include the directly affected tools in the final change summary for
  on-device testing: About, Home, File Manager, Sys Monitor, and Web Server.
- Verify with the i18n-specific tests/checks and the repository's required
  `make lint` and `make test` gates.
