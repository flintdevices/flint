# ADR-0042

Title: i18n: gettext with English text as msgid, translated at the consumption site
Status: Accepted
Category: Architecture
Tags: [i18n, gettext, localization, pixie, babel]
Keywords: tr, N_, gettext, Babel, locale, translation
Related: ADR-0003 (UI layer and screen protocol), ADR-0022 (number-row action keys and positional footer)
Date: 2026-12-15

## Context

flintdevices/flint#338 asks for additional UI languages. Flint had no
internationalization mechanism, and user-visible strings are mostly inline
literals across roughly 207 tool files and 94 shell-tool YAML files. A
translation design must keep the tool registry contract stable, preserve
pixie's independence from Flint, and allow untranslated UI to remain usable
in English.

## Decision

1. Use Python's standard-library `gettext`, with English text as the message
   identifier: `tr("Scan")`. Missing catalogs and missing translations fall
   back to the English msgid. Use `ptr()` for context and `ntr()` for plural
   forms; include placeholders in the complete msgid and format after
   translating.
2. Keep tool `name`, `category`, and `help_text` plain strings marked with
   `N_()` for extraction. Translate at the consumption site in the shell,
   `ToolScreen`, and pixie's own chrome. Do not change tool registry
   validation.
3. Keep the translation catalog in `flint/core/i18n.py`. `pixie/i18n.py`
   provides an identity translator by default; `set_language()` installs the
   Flint translator without introducing any `flint.*` import into pixie.
4. Commit `.po` catalogs and the generated `.pot` template; compile `.mo`
   catalogs during setup and package builds. Ignore compiled `.mo` files.
   Babel is a development-only dependency.
5. Add an opt-in `flint/lint/i18n_migrated.txt` list. The `i18n-guard` lint
   check prevents bare string literals in `label=`, `title=`, and
   `module_name=` arguments in files already migrated.
6. Store the selected language in `Prefs.language`, defaulting to English.
   Settings updates only the preferences it owns, preserving all other
   stored preferences.

## Alternatives Considered

1. **Key-based custom catalog.** Rejected: it requires rewriting every call
   site and introduces key churn without a benefit over English msgids.
2. **Translate chrome only as the end state.** Rejected: a hybrid translated
   chrome with untranslated tool UI does not meet the goal in issue #338.
3. **Lazy-string tool attributes.** Rejected: lazy objects would break the
   registry's string validation and complicate extraction. Translate plain
   strings where they are consumed instead.

## Consequences

- Changing an English msgid invalidates translations for that string.
- Stage 2 must measure translated action-bar labels against the 48 px slot
  limit for every catalog.
- CJK support remains blocked on a separate font spike.
- Catalog extraction and compilation are explicit developer/build steps; no
  translation is visible until a compiled catalog is installed and selected.
