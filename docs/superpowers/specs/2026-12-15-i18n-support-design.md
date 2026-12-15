# Internationalization (i18n) support — design

Issue: flintdevices/flint#338 ("Add more languages")
Status: design approved in brainstorming, pending written-spec review.

## Goal

Let flint display its UI in more than one language, selectable in Settings.
Delivered in stages: first the mechanism with English only (no visible change),
then Brazilian Portuguese plus the Settings selector, then GitHub issues for
everything else (other languages, CJK font work, per-category migration).

## Non-goals

- Chinese / Korean in this effort. They are blocked on a CJK font spike (Stage 3).
- Translating tool ids, raw command output, domain terms (deauth, PMKID,
  handshake), `flint-cli` output, or the web UI.
- Text input in non-Latin scripts (no IME exists on the device keyboard).

## Mechanism

- stdlib `gettext`, **English text as msgid**: `_("Scan")`. No per-key
  identifiers. Missing catalog or missing msgid falls back to the English text.
- `pgettext` only where one English word has distinct meanings (e.g. "Open"
  file vs. open Wi-Fi network). `ngettext` for plurals; prefer phrasing that
  avoids plurals. Format strings carry placeholders in the msgid
  (`_("Found {n} networks").format(n=n)`), never concatenation.
- **Translate at the consumption site, not in class attributes.** `name`,
  `category` and `help_text` stay plain `str`; `flint/shell/shell.py` and
  `flint/ui/tool_screen.py` translate when they read them. A no-op marker
  `N_()` flags those attributes for extraction. The tool contract and registry
  validation do not change.
- **pixie stays free of `flint.*` imports.** pixie gets a `translator` hook
  (identity by default), following the existing `theme_provider` /
  `status_provider` pattern; `flint/ui` injects the real translator at startup.
- Language lives in `Prefs.language` (default `"en"`) and is applied before the
  shell builds its menus.

## Storage layout

```
flint/locale/
├── flint.pot                    # generated, never hand-edited
└── <lang>/LC_MESSAGES/
    ├── flint.po                 # editable source, committed
    └── flint.mo                 # compiled at build, not committed
```

There is no `en` catalog. `.mo` files are shipped via `package-data` and
`make deb`; on device they land in `/opt/flint/flint/locale/`.

## Tooling

- Babel as a dev-only dependency. `make i18n-extract` regenerates the `.pot`;
  `make i18n-compile` builds the `.mo` files. Compile runs in `make setup` and
  `make deb`.
- Lint guard with a shrinking allowlist (same model as `draw-guard`): files not
  yet migrated are listed; migrated files must not contain bare user-visible
  literals.
- A small custom extractor for shell-tool YAML (`label`, `description`) — Stage 2.
- An ADR recording: gettext, English msgid, translate at consumption, pixie hook.

## Stage 1 — mechanism, English only

1. `flint/i18n` module (`_`, `N_`, `pgettext`, `ngettext`, `set_language`),
   locale lookup under `flint/locale/`, English fallback.
2. `Prefs.language` + load/save. **Fix the existing round-trip bug first**
   (reproduce with a test): `tools/system/settings.py` builds a fresh `Prefs`
   with only 7 fields on BACK, silently resetting `show_home` and
   `monitor_source`. Settings must load the stored `Prefs` and change only what
   it edits.
3. pixie `translator` hook; `flint/ui` wires it.
4. Migrate the chrome as proof: shell menus, status bar, action bar, pixie
   modals, and the Settings tool itself.
5. Tests use a fixture catalog (a fake language) to prove switching works
   without real translations. A pseudo-locale with expanded text is optional
   but is the cheapest way to find overflow.
6. Makefile targets, lint guard, ADR, `docs/i18n.md` contributor guide.

Estimate: ~3–4 days.

## Stage 2 — Brazilian Portuguese + Settings selector

- A **Language** item in Settings. `ListItem` shows its stored value as text,
  so choices are native names ("English", "Português (BR)") mapped to codes in
  the tool. Language names are never translated.
- BACK already saves and returns `"RELOAD"`; confirm the reload in
  `flint/shell/shell.py` re-reads the language and rebuilds the menus.
- `pt_BR.po` covers whatever Stage 1 migrated; unmigrated areas stay English
  (accepted and documented).
- **Width is the hard constraint.** Action-bar labels must fit 48 px
  (6 characters). `tests/test_action_bar_labels.py` currently scans literals
  by AST; it must see through `_("…")` and measure **every catalog**, not just
  English. Accented Latin glyph coverage in JetBrains Mono is tested, not
  assumed.
- Per-category migration, one PR per category (Wi-Fi, BT, NFC, IR, LoRa, RF,
  Net, …), each shrinking the lint allowlist and adding pt-BR strings.
- Open item decided with the first migrated category: translate `help_text`
  as one msgid per block, or line by line (blocks carry column alignment).

Estimate: ~2–3 days for selector and catalog plumbing; category migration is
incremental beyond that.

## Stage 3 — issues

Filed in `flintdevices/issues-internal`, with a reply on #338 linking the plan:

- Epic for i18n with a checklist.
- One issue per tool category to migrate.
- **CJK font spike** (blocks zh/ko): does the device image already ship a CJK
  font; cost of opening it on a Pi Zero-class CPU against the 16 ms `init()`
  budget; legibility of hanzi at the 12 px floor (ADR-0020); code that assumes
  `len(text)` equals pixel width; per-glyph fallback for SSIDs and tool output
  in CJK.
- One issue per additional language, depending on the spike.
- Web UI i18n and shell-tool YAML extraction as separate items.

## Implementation notes (Stage 1)

Deviations from the first draft, decided while planning:

- The translation function is `tr()`, not `_()`: `_` is already a throwaway
  variable in ~99 places in the repo.
- The module lives at `flint/core/i18n.py` (not `flint/i18n`) so every layer,
  including tools, may import it without breaking the layer table.
- `set_language()` installs the pixie hook itself instead of `flint/ui`.
- The lint guard uses an opt-in list of migrated files (`i18n_migrated.txt`)
  instead of an allowlist of unmigrated ones: same ratchet, no 250-line
  generated list.
- Pixie modals and the action bar have no built-in strings (callers pass the
  labels), so they are translated at the call sites in Stage 2. A pseudo-locale
  for overflow testing is deferred to Stage 2.

## Risks / unknowns

- Hardware/image: whether a CJK font already exists on the CardputerZero image
  is **unknown** and must be checked on device.
- Changing an English string invalidates its translations (accepted trade-off
  of English-as-key).
- Stage 2 category migration is the bulk of the work (207 tool files, 94
  shell-tool YAMLs) and never fully "finishes" as tools are added.
