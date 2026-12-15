Keep the translation catalogs in sync with the code on the current branch.

Invoke the `i18n-sync` skill and follow it exactly: wrap changed user-visible
text, run `make i18n-update`, translate new entries and review fuzzy ones for
every language present, then run `make i18n-compile`, `make i18n-check` and
`make i18n-status`. Report what is still untranslated.

## Invocation

`/i18n-sync` — no arguments.
