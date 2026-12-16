# Small tool categories i18n — design

## Intent

Complete the pt_BR UI migration for the small tool categories named in
flintdevices/issues-internal#199, following ADR-0042 and `docs/i18n.md`. This
makes Flint's existing screens consistent with the already translated shell
and other migrated categories.

## Goals and non-goals

- Translate user-visible metadata and screen strings in runtime tools under
  `tools/games`, `tools/lora`, `tools/gps`, `tools/ble`, `tools/bluetooth`,
  `tools/js`, `tools/dummy`, and `tools/companion`.
- Include BLE shell-tool metadata/help and visible YAML labels/descriptions.
- Add migrated source files to `flint/lint/i18n_migrated.txt`, update the
  pt_BR catalog, and verify action-bar widths.
- Do not change tool behavior, identifiers, raw command output, protocol or
  CLI terms, developer utilities in `tools/scripts`, or example JS scripts.

## Approaches

1. **Runtime UI only (chosen):** translate screens and tool metadata, including
   visible BLE shell-tool YAML fields. This matches the existing gettext
   architecture and the issue's goal of localizing tool screens.
2. **Also translate developer-script output and JS examples:** rejected
   because these are not Flint runtime UI and have no language-selection
   context.

## Constraints and implementation calls

- Follow the existing `tr()` / `N_()` conventions; keep raw command output,
  IDs, and domain/CLI terms untranslated.
- Treat `help_text` as one message per block and preserve controls/key names.
- Keep slot labels within 48 px in pt_BR; do not alter actions to achieve fit.
- Run `make i18n-sync`, resolve all new/fuzzy pt_BR entries, then verify with
  `make i18n-check`, relevant tests, `make lint`, and `make test`.
- This migration may include existing radio/security tools, but changes only
  their UI text, not their operations or targets.
