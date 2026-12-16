# i18n Catalog Sync (tooling + `i18n-sync` skill) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. For the skill itself (Task 3) also follow superpowers:writing-skills.

**Goal:** Keep `flint/locale/` in sync with the code when screens or tools are added, changed or deleted: a deterministic gate in `make lint` plus an `i18n-sync` skill (and `/i18n-sync` command) that does the judgment work (wrap strings, translate, review fuzzy entries).

**Architecture:** One Python module owns extraction (`flint/lint/i18n_extract.py`, single source of the Babel keywords). A second module (`flint/lint/i18n_check.py`, console script `i18n-check`) re-extracts into a temp file and fails when the committed `.pot` is stale, when any `.po` is out of step with the source, has obsolete or fuzzy entries, or a translation uses a placeholder the source does not have. Untranslated entries never fail (English fallback is accepted); `make i18n-status` reports coverage. The skill orchestrates `make i18n-update`, translation and review, and the authoring skills point to it so new code is born translatable.

**Tech Stack:** Python 3.11, Babel (already a dev dependency from Stage 1), pytest.

**Depends on:** `docs/superpowers/plans/2026-12-15-i18n-stage1-mechanism.md` merged into `develop` (provides `flint/core/i18n.py`, `babel.cfg`, `flint/locale/flint.pot`, the Makefile `i18n-*` targets, `i18n-guard`, `docs/i18n.md`). This plan does not edit that plan.

**Working rules**

- All work happens in a **git worktree created from `develop`, on its own branch, and ends with a PR into `develop`** (Task 0 and Task 6).
- `PYTHONPATH=$PWD` on every pytest call inside the worktree.
- Every commit message ends with the trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` (second `-m`).
- Targeted tests while working; full `make lint` and `make test` once in Task 6. Do not launch the pygame app.

## File Structure

| File | Action | Responsibility |
|---|---|---|
| `flint/lint/i18n_extract.py` | create | Babel extraction with the project keywords (single source of truth) |
| `flint/lint/i18n_check.py` | create | `i18n-check`: staleness/obsolete/fuzzy/placeholder gate, `--status` report |
| `Makefile` | modify | `i18n-extract` uses the module; add `i18n-update`, `i18n-check`, `i18n-status`; chain into `lint` |
| `pyproject.toml` | modify | `i18n-check` console script |
| `.claude/skills/i18n-sync/SKILL.md` | create | the sync workflow |
| `.claude/commands/i18n-sync.md` | create | thin `/i18n-sync` wrapper |
| `.claude/skills/{pixie-screen-authoring,pixie-widget-authoring,ui-implementation,shell-tool-implementation}/SKILL.md`, `tools/CLAUDE.md`, `CLAUDE.md`, `docs/i18n.md` | modify | point authors to `tr()` and `/i18n-sync` |
| `tests/test_i18n_extract.py`, `tests/test_i18n_check.py` | create | tests |

---

### Task 0: Worktree from develop

- [ ] **Step 1: Confirm Stage 1 is merged**

```bash
cd /home/marivaldo/git/flint
git fetch origin
git log --oneline origin/develop | grep -i "i18n" | head
git show origin/develop:flint/core/i18n.py >/dev/null && echo stage1-present
```

Expected: `stage1-present`. If it fails, stop: this plan depends on Stage 1 and must wait for its PR.

- [ ] **Step 2: Make sure develop is not ahead of origin, then create the worktree**

```bash
git log --oneline origin/develop..develop
git worktree add ../flint-i18n-sync -b feat/i18n-sync origin/develop
cd ../flint-i18n-sync
make setup
```

Expected: the `git log` prints nothing (otherwise stop and ask the user); the branch is `feat/i18n-sync`.

- [ ] **Step 3: Move this plan into the worktree and commit it**

```bash
mkdir -p docs/superpowers/plans
mv /home/marivaldo/git/flint/docs/superpowers/plans/2026-12-15-i18n-sync-skill.md docs/superpowers/plans/
git add docs/superpowers/plans
git commit -m "docs(i18n): add catalog sync skill plan" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 4: Refresh the template and see whether it was already stale**

```bash
make i18n-extract
git status --short flint/locale
```

Expected: no change. If `flint/locale/flint.pot` shows as modified, strings changed after Stage 1 extracted it; keep the refreshed file, it is committed in Task 2.

---

### Task 1: Single-source extraction module

**Files:**
- Create: `flint/lint/i18n_extract.py`
- Test: `tests/test_i18n_extract.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_i18n_extract.py`:

```python
from __future__ import annotations

from pathlib import Path

from babel.messages.pofile import read_po

from flint.lint import i18n_extract


def test_extract_collects_literals_markers_context_and_plurals(tmp_path: Path):
    (tmp_path / "babel.cfg").write_text("[python: **.py]\n")
    (tmp_path / "mod.py").write_text(
        "from flint.core.i18n import tr, N_, ptr, ntr\n"
        'a = tr("Scan")\n'
        'b = N_("Settings")\n'
        'c = ptr("wifi-security", "Open")\n'
        'd = ntr("1 network", "{n} networks", n)\n'
        "e = tr(name)\n"          # dynamic: must be ignored
    )
    out = tmp_path / "out.pot"
    i18n_extract.extract(out, root=tmp_path)
    with open(out, "rb") as fh:
        catalog = read_po(fh)
    ids = {(m.context, m.id) for m in catalog if m.id}
    assert ids == {
        (None, "Scan"),
        (None, "Settings"),
        ("wifi-security", "Open"),
        (None, ("1 network", "{n} networks")),
    }


def test_the_repo_extraction_finds_the_settings_tool(tmp_path: Path):
    out = tmp_path / "repo.pot"
    i18n_extract.extract(out)
    with open(out, "rb") as fh:
        ids = {m.id for m in read_po(fh) if m.id}
    assert "Settings" in ids
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_extract.py -v`
Expected: FAIL, `ImportError: cannot import name 'i18n_extract'`.

- [ ] **Step 3: Implement**

Create `flint/lint/i18n_extract.py`:

```python
"""Extract translatable strings into a .pot — the single source of the keywords.

Used by ``make i18n-extract`` and by ``i18n-check`` so the committed template
and the freshness check can never disagree about what counts as a message.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
DEFAULT_OUTPUT = _REPO_ROOT / "flint" / "locale" / "flint.pot"

# tr("x"), N_("x"), ptr("context", "x"), ntr("one", "many", n)
KEYWORDS = ("tr", "N_", "ptr:1c,2", "ntr:1,2")


def extract(output: Path, root: Path = _REPO_ROOT) -> None:
    """Write the template for the tree under *root* to *output*."""
    from babel.messages.frontend import CommandLineInterface

    argv = [
        "pybabel", "-q", "extract",
        "-F", str(root / "babel.cfg"),
        "--no-location", "--sort-output",
        "--project", "flint",
    ]
    for keyword in KEYWORDS:
        argv += ["-k", keyword]
    argv += ["-o", str(output), str(root)]
    status = CommandLineInterface().run(argv)
    if status:
        raise RuntimeError(f"pybabel extract failed with status {status}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract translatable strings.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    extract(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_extract.py -v`
Expected: 2 passed. If pybabel rejects the global `-q`, remove `"-q"` from `argv` (the status lines are only noise) and re-run.

- [ ] **Step 5: Commit**

```bash
git add flint/lint/i18n_extract.py tests/test_i18n_extract.py
git commit -m "feat(i18n): add single-source extraction module" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: `i18n-check` gate, Makefile wiring

**Files:**
- Create: `flint/lint/i18n_check.py`
- Modify: `Makefile`, `pyproject.toml`
- Test: `tests/test_i18n_check.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_i18n_check.py`:

```python
from __future__ import annotations

from pathlib import Path

from flint.lint import i18n_check

_HEADER = r'''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\n"
"Language: pt_BR\n"
"Plural-Forms: nplurals=2; plural=(n > 1);\n"

'''

POT = 'msgid "Scan"\nmsgstr ""\n\nmsgid "Stop"\nmsgstr ""\n'
PO_FULL = 'msgid "Scan"\nmsgstr "Escanear"\n\nmsgid "Stop"\nmsgstr "Parar"\n'


def _write(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_HEADER + body, encoding="utf-8")
    return path


def _tree(tmp_path: Path, pot: str, po: str | None = None) -> tuple[Path, Path]:
    locale = tmp_path / "locale"
    _write(locale / "flint.pot", pot)
    fresh = _write(tmp_path / "fresh.pot", pot)
    if po is not None:
        _write(locale / "pt_BR" / "LC_MESSAGES" / "flint.po", po)
    return locale, fresh


def _run(locale: Path, fresh: Path, *extra: str) -> int:
    return i18n_check.main(["--locale-dir", str(locale), "--fresh-pot", str(fresh), *extra])


def test_in_sync_passes(tmp_path):
    locale, fresh = _tree(tmp_path, POT, PO_FULL)
    assert _run(locale, fresh) == 0


def test_untranslated_entries_do_not_fail(tmp_path):
    locale, fresh = _tree(tmp_path, POT, 'msgid "Scan"\nmsgstr ""\n\nmsgid "Stop"\nmsgstr ""\n')
    assert _run(locale, fresh) == 0


def test_no_catalogs_only_checks_the_template(tmp_path):
    locale, fresh = _tree(tmp_path, POT)
    assert _run(locale, fresh) == 0


def test_stale_template_fails(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT)
    _write(fresh, POT + 'msgid "New"\nmsgstr ""\n')
    assert _run(locale, fresh) == 1
    out = capsys.readouterr().out
    assert "stale" in out and "New" in out


def test_catalog_missing_an_entry_fails(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, 'msgid "Scan"\nmsgstr "Escanear"\n')
    assert _run(locale, fresh) == 1
    assert "Stop" in capsys.readouterr().out


def test_catalog_entry_gone_from_source_fails(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, PO_FULL + '\nmsgid "Gone"\nmsgstr "Ido"\n')
    assert _run(locale, fresh) == 1
    assert "Gone" in capsys.readouterr().out


def test_obsolete_entries_fail(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, PO_FULL + '\n#~ msgid "Old"\n#~ msgstr "Velho"\n')
    assert _run(locale, fresh) == 1
    assert "obsolete" in capsys.readouterr().out


def test_fuzzy_entries_fail(tmp_path, capsys):
    po = '#, fuzzy\nmsgid "Scan"\nmsgstr "Escanear?"\n\nmsgid "Stop"\nmsgstr "Parar"\n'
    locale, fresh = _tree(tmp_path, POT, po)
    assert _run(locale, fresh) == 1
    assert "fuzzy" in capsys.readouterr().out


def test_unknown_placeholder_fails(tmp_path, capsys):
    pot = 'msgid "Found {n} networks"\nmsgstr ""\n'
    locale, fresh = _tree(tmp_path, pot, 'msgid "Found {n} networks"\nmsgstr "Achei {x} redes"\n')
    assert _run(locale, fresh) == 1
    assert "{x}" in capsys.readouterr().out


def test_omitting_a_placeholder_is_allowed(tmp_path):
    pot = 'msgid "Found {n} networks"\nmsgstr ""\n'
    locale, fresh = _tree(tmp_path, pot, 'msgid "Found {n} networks"\nmsgstr "Redes encontradas"\n')
    assert _run(locale, fresh) == 0


def test_plural_entries_are_checked(tmp_path):
    pot = 'msgid "1 network"\nmsgid_plural "{n} networks"\nmsgstr[0] ""\nmsgstr[1] ""\n'
    po = 'msgid "1 network"\nmsgid_plural "{n} networks"\nmsgstr[0] "1 rede"\nmsgstr[1] "{n} redes"\n'
    locale, fresh = _tree(tmp_path, pot, po)
    assert _run(locale, fresh) == 0


def test_status_reports_coverage_and_never_fails(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, 'msgid "Scan"\nmsgstr "Escanear"\n\nmsgid "Stop"\nmsgstr ""\n')
    assert _run(locale, fresh, "--status") == 0
    out = capsys.readouterr().out
    assert "pt_BR" in out and "1/2" in out
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_check.py -v`
Expected: FAIL, `ImportError: cannot import name 'i18n_check'`.

- [ ] **Step 3: Implement the gate**

Create `flint/lint/i18n_check.py`:

```python
"""i18n_check — catalogs must be in sync with the source.

Fails (exit 1) when:
  * the committed flint.pot is stale (differs from a fresh extraction);
  * a language catalog lacks a source message, or keeps one the source no longer has;
  * a catalog has obsolete (#~) or fuzzy entries (run ``make i18n-update``, then
    review the fuzzy ones);
  * a translation uses a {placeholder} its source message does not have
    (``str.format`` would raise at runtime).

Untranslated entries never fail: English is the accepted fallback.
``--status`` prints per-language coverage and always exits 0.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
_LOCALE_DIR = _REPO_ROOT / "flint" / "locale"
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")


def _load(path: Path):
    from babel.messages.pofile import read_po

    with open(path, "rb") as fh:
        return read_po(fh)


def _messages(catalog) -> dict[tuple, object]:
    return {(m.context, m.id): m for m in catalog if m.id}


def _label(key: tuple) -> str:
    context, msgid = key
    text = msgid if isinstance(msgid, str) else " | ".join(msgid)
    return f"[{context}] {text!r}" if context else repr(text)


def _forms(value) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(value)


def _placeholders(texts: tuple[str, ...]) -> set[str]:
    return {p for text in texts for p in _PLACEHOLDER.findall(text)}


def _is_translated(message) -> bool:
    return all(form.strip() for form in _forms(message.string))


@dataclass
class _Status:
    language: str
    total: int
    translated: int
    fuzzy: int


def _check_catalog(language: str, source_keys: set[tuple], catalog) -> tuple[list[str], _Status]:
    problems: list[str] = []
    own = _messages(catalog)
    for key in sorted(source_keys - own.keys(), key=repr):
        problems.append(f"{language}: missing {_label(key)} (run make i18n-update)")
    for key in sorted(own.keys() - source_keys, key=repr):
        problems.append(f"{language}: no longer in source {_label(key)} (run make i18n-update)")
    if catalog.obsolete:
        problems.append(f"{language}: {len(catalog.obsolete)} obsolete entries (run make i18n-update)")

    fuzzy = translated = 0
    for key, message in own.items():
        if message.fuzzy:
            fuzzy += 1
            problems.append(f"{language}: fuzzy {_label(key)} — review the translation, then drop the flag")
            continue
        if not _is_translated(message):
            continue
        translated += 1
        extra = _placeholders(_forms(message.string)) - _placeholders(_forms(message.id))
        if extra:
            problems.append(
                f"{language}: {_label(key)} uses {sorted(extra)} which the source does not have"
            )
    return problems, _Status(language, len(own), translated, fuzzy)


def _fresh_template(fresh_pot: Path | None) -> tuple[Path, tempfile.TemporaryDirectory | None]:
    if fresh_pot is not None:
        return fresh_pot, None
    from flint.lint.i18n_extract import extract

    tmp = tempfile.TemporaryDirectory()
    out = Path(tmp.name) / "fresh.pot"
    extract(out)
    return out, tmp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check translation catalogs against the source.")
    parser.add_argument("--locale-dir", type=Path, default=_LOCALE_DIR)
    parser.add_argument("--fresh-pot", type=Path, default=None,
                        help="use this template instead of extracting (tests)")
    parser.add_argument("--status", action="store_true", help="print coverage; exit 0")
    args = parser.parse_args(argv)

    fresh_path, tmp = _fresh_template(args.fresh_pot)
    try:
        source_keys = set(_messages(_load(fresh_path)))
        problems: list[str] = []
        statuses: list[_Status] = []

        committed = args.locale_dir / "flint.pot"
        if not committed.exists():
            problems.append("flint.pot is missing (run make i18n-extract)")
        else:
            committed_keys = set(_messages(_load(committed)))
            for key in sorted(source_keys - committed_keys, key=repr):
                problems.append(f"flint.pot is stale: missing {_label(key)} (run make i18n-extract)")
            for key in sorted(committed_keys - source_keys, key=repr):
                problems.append(f"flint.pot is stale: still has {_label(key)} (run make i18n-extract)")

        for po in sorted(args.locale_dir.glob("*/LC_MESSAGES/flint.po")):
            found, status = _check_catalog(po.parent.parent.name, source_keys, _load(po))
            problems.extend(found)
            statuses.append(status)
    finally:
        if tmp is not None:
            tmp.cleanup()

    if args.status:
        for s in statuses:
            pct = round(100 * s.translated / s.total) if s.total else 100
            print(f"{s.language:<10} {s.translated}/{s.total} ({pct}%)  fuzzy={s.fuzzy}")
        if not statuses:
            print("no language catalogs yet")
        return 0

    if problems:
        print("[i18n-check] FAIL — catalogs are out of sync with the source:")
        for p in problems:
            print(f"  {p}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_check.py -v`
Expected: 12 passed. If the fuzzy or obsolete tests fail because Babel parsed the file differently, print `catalog.obsolete` and `m.flags` for that fixture before changing the implementation.

- [ ] **Step 5: Wire the Makefile and the console script**

In `pyproject.toml`, under `[project.scripts]` next to `i18n-guard`:

```toml
i18n-check = "flint.lint.i18n_check:main"
```

In `Makefile`: add `i18n-update i18n-check i18n-status` to `.PHONY`; replace the body of the Stage 1 `i18n-extract` target and delete the `I18N_KEYWORDS` variable (the keywords now live in `i18n_extract.py`); add the new targets (recipes use tabs):

```make
i18n-extract:
	$(VENV)/bin/python -m flint.lint.i18n_extract

# Re-extract, then merge new/changed messages into every language catalog.
# Changed English text becomes a fuzzy entry (previous msgid kept) for review;
# removed messages are dropped (git history keeps them).
i18n-update: i18n-extract
	@if ls flint/locale/*/LC_MESSAGES/flint.po >/dev/null 2>&1; then \
	  $(VENV)/bin/pybabel update -D flint -i flint/locale/flint.pot -d flint/locale \
	    --ignore-obsolete --previous; \
	else \
	  echo "[i18n] no catalogs to update"; \
	fi

i18n-check:
	$(VENV)/bin/i18n-check

i18n-status:
	$(VENV)/bin/i18n-check --status
```

Append `&& $(VENV)/bin/i18n-check` to the end of the `lint` recipe.

- [ ] **Step 6: Reinstall, refresh the template, and run the gate on the real repo**

```bash
.venv/bin/pip install -e ".[dev]"
make i18n-extract
make i18n-check
make i18n-status
```

Expected: `i18n-check` exits 0 (no output) and `i18n-status` prints `no language catalogs yet` (or one line per catalog if Stage 2 has landed). If `i18n-check` reports a stale template, `make i18n-extract` already refreshed it: re-run, then commit the new `flint.pot`.

- [ ] **Step 7: Commit**

```bash
git add flint/lint/i18n_check.py tests/test_i18n_check.py Makefile pyproject.toml flint/locale/flint.pot
git commit -m "feat(i18n): add i18n-check gate and i18n-update/status targets" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The `i18n-sync` skill and `/i18n-sync` command

Follow superpowers:writing-skills for the final wording pass. The `description` must state only when to use the skill, not summarize the workflow.

**Files:**
- Create: `.claude/skills/i18n-sync/SKILL.md`, `.claude/commands/i18n-sync.md`

- [ ] **Step 1: Create the skill**

Create `.claude/skills/i18n-sync/SKILL.md`:

````markdown
---
name: i18n-sync
description: Use when a change adds, edits or removes user-visible text (screens, tools, help_text, labels, shell-tool YAML), when asked to sync or update translations or the locale catalogs, or when `make i18n-check` fails.
---

# i18n Sync

## Overview

flint translates with gettext and **English text as the key** (ADR-0042,
`docs/i18n.md`). A change to a screen can leave the catalogs behind in four
ways: a new string nobody wrapped, a changed English string whose translation
no longer matches, a deleted string left in the `.po` files, or a stale
`flint/locale/flint.pot`. `make i18n-check` (part of `make lint`) detects all
of them; this skill is how to fix them properly.

## Workflow

1. **Find what changed.**
   ```bash
   git diff origin/develop --name-only
   ```
   Look at changed `tools/**`, `pixie/**`, `flint/ui/**`, `flint/shell/**` files
   and `tools/**/*.yaml`.

2. **Wrap new or changed user-visible text** in each changed file
   (`from flint.core.i18n import tr, N_`; inside `pixie/` use `pixie.i18n`):
   - `label=tr("Scan")`, `title=tr("…")`, `module_name=tr("…")`
   - class attributes `name`, `category`, `help_text`: `N_("…")` (never `tr` at
     class level — the shell/`ToolScreen` translate when they read them)
   - action-bar labels and key-hint labels: wrap the label, never the key name
   - format strings keep placeholders in the msgid: `tr("Found {n} networks").format(n=n)`;
     never concatenate translated pieces; plurals use `ntr`, context uses `ptr`
   - do not translate ids, raw command output, or domain terms (deauth, PMKID, handshake)
   Add each fully migrated file to `flint/lint/i18n_migrated.txt`. Remove a
   file from it when the file is deleted.

3. **Update the catalogs.**
   ```bash
   make i18n-update
   ```
   This refreshes `flint.pot` and merges into every `flint/locale/<lang>/LC_MESSAGES/flint.po`:
   new messages arrive empty, a changed English message arrives as `#, fuzzy`
   with the old text under `#|`, removed messages are dropped.

4. **Translate, for each language directory present.**
   - Fill every new empty `msgstr` (and every `msgstr[n]` of a plural).
   - For each fuzzy entry compare the `#|` previous text with the new
     `msgid`, fix the translation if the meaning changed, then delete the
     `#, fuzzy` line (and the `#|` lines).
   - Keep placeholders exactly (`{n}`); you may drop one, never invent one.
   - Action-bar labels must fit 48 px (about 6 characters); prefer a short
     word over truncation. `tests/test_action_bar_labels.py` measures them.
   - Only translate languages you can write confidently (pt_BR). For any
     other language leave new entries empty (English fallback) and say so in
     the PR; if the user asked for a machine translation, say that it needs
     native-speaker review.

5. **Verify.**
   ```bash
   make i18n-compile
   make i18n-check
   make i18n-status
   FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py tests/test_action_bar_labels.py -v
   ```
   `i18n-check` must exit 0. `i18n-status` shows what is still untranslated;
   report it, do not hide it.

6. **Commit the catalogs separately** from the code change:
   `chore(i18n): sync catalogs`.

## Rules

- Never edit `flint.pot` by hand; always `make i18n-extract` / `i18n-update`.
- Never leave `#, fuzzy` entries: the gate fails and a fuzzy entry is not used at runtime.
- Never "fix" `i18n-check` by deleting catalog entries or by editing the check.
- `.mo` files are build artifacts (gitignored). Do not commit them.
- A changed English string invalidates its translation by design. If the
  change is only a typo fix that keeps the meaning, keep the old translation
  after reviewing the fuzzy entry.

## Common mistakes

| Mistake | Effect |
|---|---|
| `tr()` on a class attribute | text frozen at import time, language switch ignored |
| Translating then concatenating | word order breaks in other languages |
| Forgetting `i18n_migrated.txt` | guard never protects the file |
| Deleting a screen but not its list entry | `i18n-guard` fails: file listed but not found |
| Resolving fuzzy by only removing the flag | stale or wrong translation ships |
````

- [ ] **Step 2: Create the command**

Create `.claude/commands/i18n-sync.md`:

```markdown
Keep the translation catalogs in sync with the code on the current branch.

Invoke the `i18n-sync` skill and follow it exactly: wrap changed user-visible
text, run `make i18n-update`, translate new entries and review fuzzy ones for
every language present, then run `make i18n-compile`, `make i18n-check` and
`make i18n-status`. Report what is still untranslated.

## Invocation

`/i18n-sync` — no arguments.
```

- [ ] **Step 3: Commit**

```bash
git add .claude/skills/i18n-sync .claude/commands/i18n-sync.md
git commit -m "feat(i18n): add i18n-sync skill and command" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Make authors reach the skill

Without this, new screens are written with bare literals first and fixed later.

**Files:**
- Modify: `.claude/skills/pixie-screen-authoring/SKILL.md`, `.claude/skills/pixie-widget-authoring/SKILL.md`, `.claude/skills/ui-implementation/SKILL.md`, `.claude/skills/shell-tool-implementation/SKILL.md`, `tools/CLAUDE.md`, `CLAUDE.md`, `docs/i18n.md`

- [ ] **Step 1: Append a Translations section to the four authoring skills**

```bash
for s in pixie-screen-authoring pixie-widget-authoring ui-implementation shell-tool-implementation; do
cat >> .claude/skills/$s/SKILL.md <<'EOF'

## Translations

User-visible text is translated with gettext (`docs/i18n.md`, ADR-0042).
Write it translatable from the first draft: `tr("…")` for labels and titles,
`N_("…")` for `name`/`category`/`help_text` class attributes (inside `pixie/`
import from `pixie.i18n`), placeholders in the msgid, no concatenation of
translated pieces. Before the PR run `/i18n-sync` so the catalogs and
`flint/lint/i18n_migrated.txt` are updated.
EOF
done
```

For `shell-tool-implementation`, also note in that section that YAML `label` and `description` fields are not extracted automatically yet (Stage 2 item); keep them English and say so in the PR.

- [ ] **Step 2: Add the step to `tools/CLAUDE.md`**

In `tools/CLAUDE.md`, after the line `5. Open a PR` (end of "Add a new tool (5 steps)"), add:

```markdown

User-visible text must be translatable: `tr("…")` for labels, `N_("…")` for
`name`, `category` and `help_text`. Run `/i18n-sync` before opening the PR (see
[docs/i18n.md](../docs/i18n.md)).
```

- [ ] **Step 3: List the new assets in `CLAUDE.md` and extend `docs/i18n.md`**

In `CLAUDE.md`, add `/i18n-sync` to the slash commands list and `i18n-sync` to the skills list of "Claude Code project assets".

Append to `docs/i18n.md`:

```markdown

## Keeping catalogs in sync

| Command | What it does |
|---|---|
| `make i18n-update` | re-extract, then merge new/changed messages into every language catalog |
| `make i18n-check` | the gate (part of `make lint`): stale template, missing/removed/obsolete/fuzzy entries, unknown placeholders |
| `make i18n-status` | per-language coverage; untranslated entries are allowed (English fallback) |
| `/i18n-sync` | the guided workflow for a change that touches user-visible text |

When a screen is added, edited or deleted: wrap the strings, run
`make i18n-update`, translate new entries, review fuzzy ones (a changed English
string arrives fuzzy), then `make i18n-check`.
```

- [ ] **Step 4: Commit**

```bash
git add .claude/skills tools/CLAUDE.md CLAUDE.md docs/i18n.md
git commit -m "docs(i18n): point authoring skills and guides to /i18n-sync" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Dry-run the workflow end to end

The skill only counts as working if the gate catches real drift and the workflow clears it. Use a scratch catalog; do not commit anything from this task.

- [ ] **Step 1: Create a throwaway language and make it fully translated**

```bash
make i18n-init LANG_CODE=pt_BR      # skip if Stage 2 already added pt_BR
.venv/bin/python - <<'EOF'
from pathlib import Path
from babel.messages.pofile import read_po, write_po
p = Path("flint/locale/pt_BR/LC_MESSAGES/flint.po")
cat = read_po(open(p, "rb"))
for m in cat:
    if m.id and not m.string:
        m.string = "x " + (m.id if isinstance(m.id, str) else m.id[0])
write_po(open(p, "wb"), cat)
EOF
make i18n-check && echo baseline-clean
```

Expected: `baseline-clean`.

- [ ] **Step 2: Introduce the three kinds of drift**

In `tools/system/settings.py` (scratch edits, to be reverted): change `tr("Beep")` to `tr("Sound")` (changed string), add `label=tr("Brightness")` to a new `ListItem` (new string), and delete the `tr("Menu")` row (removed string).

- [ ] **Step 3: See the gate fail for the right reasons**

Run: `make i18n-check`
Expected: exit 1, listing the stale template (`Sound`, `Brightness` added, `Beep`, `Menu` removed).

- [ ] **Step 4: Follow the skill's workflow literally**

Run `make i18n-update`, then check the catalog:

```bash
grep -n -B2 -A3 "Sound\|Brightness" flint/locale/pt_BR/LC_MESSAGES/flint.po
make i18n-check
```

Expected: `Brightness` empty, `Sound` marked `#, fuzzy` with `#| msgid "Beep"`, `Menu` and `Beep` gone; `i18n-check` still fails (fuzzy). Translate `Brightness`, fix `Sound` and delete its fuzzy and `#|` lines, then `make i18n-compile && make i18n-check`.
Expected: exit 0.

- [ ] **Step 5: Revert everything from this task**

```bash
git checkout -- tools/system/settings.py flint/locale
rm -rf flint/locale/pt_BR
git status --short
```

Expected: clean (apart from any `flint.pot` refresh already committed in Task 2). Record in the PR description that the dry run passed; if the skill text was unclear at any step, fix `SKILL.md` and commit that fix.

---

### Task 6: Full verification and pull request into develop

- [ ] **Step 1: Lint and tests**

```bash
make lint
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy make test
```

Expected: both exit 0, `i18n-check` included in lint. `test_init_returns_under_16ms` (pmkid) is known flaky on WSL2: re-run it alone before treating it as a regression.

- [ ] **Step 2: Push and open the PR into develop**

```bash
git push -u origin feat/i18n-sync
gh pr create --base develop --head feat/i18n-sync \
  --title "feat(i18n): keep translation catalogs in sync (i18n-check gate and i18n-sync skill)" \
  --body "$(cat <<'EOF'
## Summary

Follow-up to the i18n mechanism (Stage 1). Catalogs can drift when screens are added, changed or deleted; this adds the deterministic gate and the guided workflow.

- `flint/lint/i18n_extract.py`: single source of the Babel keywords; `make i18n-extract` uses it.
- `i18n-check` (in `make lint`): fails on a stale `flint.pot`, missing/removed/obsolete/fuzzy catalog entries, and translations using a `{placeholder}` the source lacks. Untranslated entries are allowed (English fallback).
- `make i18n-update` (extract + `pybabel update`, changed English becomes fuzzy) and `make i18n-status` (coverage per language).
- `i18n-sync` skill and `/i18n-sync` command; the pixie/ui/shell-tool authoring skills, `tools/CLAUDE.md` and `docs/i18n.md` point to them.
- Dry-run of the workflow done on a throwaway pt_BR catalog (new, changed and deleted strings), nothing committed from it.

## Tools affected (test on hardware)

Infrastructure only: lint, Makefile targets, skills and docs. No file under `tools/<category>/` changed and no runtime code path changed, so there is nothing to test on hardware.

## Test plan

- [ ] `make lint` and `make test` pass
- [ ] `make i18n-check` exits 0 on a clean tree and fails after editing a `tr("…")` string without running `make i18n-update`

🤖 Generated with [Claude Code](https://claude.com/claude-code)
EOF
)"
```

Expected: a PR URL targeting `develop`. Report it to the user.

- [ ] **Step 3: After the PR is merged (not before), clean up**

```bash
cd /home/marivaldo/git/flint
git worktree remove ../flint-i18n-sync
git branch -d feat/i18n-sync
```
