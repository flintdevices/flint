# BadKB i18n migration — design

Issue: flintdevices/issues-internal#198
Status: approved

## Intent

Make BadKB's user-facing UI available in Brazilian Portuguese while keeping
English fallback and leaving payload execution and USB HID behavior unchanged.

## Goals and non-goals

- Migrate all six production Python modules in `tools/badkb/` to the existing
  gettext conventions and register them in `i18n_migrated.txt`.
- Add and review pt_BR translations for extracted BadKB messages.
- Keep every translated action-bar label within the 48 px slot limit.
- Do not translate tool identifiers, payload content, raw external errors,
  domain terms, or USB gadget identity/configuration values.
- Do not change tool behavior or the gettext architecture.

## Approaches

- **Migrate all six production modules (chosen):** covers both registered tools
  and visible helper-generated errors, matching the issue's category-wide
  requirement.
- **Migrate only the two registered tool modules:** smaller diff, but leaves
  user-visible messages from helper modules outside the catalog and does not
  satisfy the stated category-wide scope.

## Constraints and implementation calls

- Follow ADR-0042 and `docs/i18n.md`: use `N_()` for class metadata/help blocks
  and `tr()` where interface strings are consumed.
- Keep technical terms and configuration values unchanged in Portuguese
  translations where appropriate.
- Run the i18n sync workflow, review new/fuzzy catalog entries, and verify
  action-bar widths, `make i18n-check`, `make lint`, and `make test`.
- The language-selector issue blocks on-device language-selection verification;
  local catalog and automated checks remain in scope.
