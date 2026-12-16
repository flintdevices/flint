## Summary

<!-- What does this PR do, and why? -->

Closes #<!-- issue number -->

## Checklist

- [ ] `make test` passes
- [ ] `make lint` passes
- [ ] User-visible text uses `tr()`; `make i18n-sync` run and new entries translated (or "no text changed")
- [ ] Tool id matches `[a-z0-9_]{1,32}` (if adding/renaming a tool)
- [ ] `deinit` is idempotent
- [ ] No blocking calls in `init` (use worker threads)
- [ ] New HAL functions have a corresponding mock
- [ ] Key hints use `render_key_hints()` / `render_action_bar()` — no hardcoded hint strings, never both on the same screen
- [ ] Keyboard availability checked via `ctx.capabilities.has_keyboard` if relevant
- [ ] No UI components re-implemented inline (use `flint.ui.widgets`)
- [ ] This PR targets `develop`, not `main`

See [docs/contributing.md](../docs/contributing.md) for the full non-negotiable rules this checklist is drawn from.
