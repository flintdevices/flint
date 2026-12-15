# i18n Stage 1 (mechanism, English only) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a gettext-based translation mechanism to flint (English only, no visible change), fix the Settings `Prefs` round-trip bug that would erase a saved language, and prove the mechanism end to end with a fixture catalog.

**Architecture:** `flint/core/i18n.py` wraps stdlib `gettext` with English text as msgid (`tr("Scan")`), falling back to the msgid. `pixie/i18n.py` is an identity hook that `flint.core.i18n.set_language()` points at the real translator, so pixie never imports `flint.*`. Translation happens at the consumption sites (shell menus, `ToolScreen`, pixie chrome), never in tool class attributes (`N_()` only marks them for extraction).

**Tech Stack:** Python 3.11 stdlib `gettext`; Babel (`pybabel`, dev-only) for extract/compile; pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-i18n-support-design.md` (deviations from it are recorded in Task 10).

**Working rules for this plan**

- **All work happens in a git worktree created from `develop`, on its own branch, and ends with a pull request into `develop`** (Task 0 and Task 11). Never commit to `develop` directly.
- Use `PYTHONPATH=$PWD` on every pytest call inside the worktree, otherwise pytest imports the main checkout through the editable install.
- Every commit message ends with the trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` (shown as a second `-m`).
- Targeted tests while working; the full `make lint` and `make test` run once in Task 11.
- Do not launch the pygame app. Everything here is verified by tests.
- Function name is `tr`, not `_`: `_` is already used as a throwaway variable in ~99 places in this repo.

## File Structure

| File | Action | Responsibility |
|---|---|---|
| `flint/core/i18n.py` | create | `set_language`, `get_language`, `tr`, `ptr`, `ntr`, `N_`, `available_languages`, `LOCALE_DIR` |
| `pixie/i18n.py` | create | identity hook: `set_translator`, `tr`, `N_` (zero `flint.*` imports) |
| `flint/core/prefs.py` | modify | `Prefs.language`, load it |
| `tools/system/settings.py` | modify | stop dropping prefs on save; migrate its strings to `tr`/`N_` |
| `flint/shell/shell.py` | modify | apply language in `_build`; translate menu labels |
| `flint/ui/tool_screen.py` | modify | translate tool name, error title, help title and body |
| `pixie/screens/carousel_screen.py`, `pixie/screens/list_menu_screen.py`, `pixie/status_bar.py` | modify | translate built-in chrome strings |
| `flint/lint/i18n_guard.py`, `flint/lint/i18n_migrated.txt` | create | lint guard over an opt-in list of migrated files |
| `babel.cfg`, `Makefile`, `pyproject.toml`, `flint/locale/flint.pot` | create/modify | extraction, compile, packaging |
| `tests/conftest.py` | modify | `use_language` fixture (throwaway catalog) |
| `tests/test_i18n.py`, `pixie/tests/test_i18n.py`, `tests/test_chrome_i18n.py`, `tests/test_i18n_guard.py` | create | tests |
| `adr/architecture/0042-…`, `adr/INDEX.md`, `docs/i18n.md`, `AGENTS.md`, spec | create/modify | documentation |

---

### Task 0: Worktree from develop

**Files:** none in the repo yet.

- [ ] **Step 1: Make sure develop is not ahead of origin**

```bash
cd /home/marivaldo/git/flint
git fetch origin
git log --oneline origin/develop..develop
```

Expected: no output. If commits are listed, stop and ask the user: the PR would carry unpushed commits.

- [ ] **Step 2: Create the worktree and branch from origin/develop**

```bash
git worktree add ../flint-i18n -b feat/i18n-support origin/develop
cd ../flint-i18n
git branch --show-current
```

Expected: `feat/i18n-support`. (REQUIRED SUB-SKILL: superpowers:using-git-worktrees if the harness offers a native worktree tool.)

- [ ] **Step 3: Give the worktree its own venv**

```bash
cd /home/marivaldo/git/flint-i18n
make setup
```

Expected: ends with `pygame OK` and the tool-binaries check. This installs the editable package pointing at the worktree.

- [ ] **Step 4: Move the spec and plan into the worktree and commit them**

The spec and this plan were written as untracked files in the main checkout.

```bash
mkdir -p docs/superpowers/specs docs/superpowers/plans
mv /home/marivaldo/git/flint/docs/superpowers/specs/2026-12-15-i18n-support-design.md docs/superpowers/specs/
mv /home/marivaldo/git/flint/docs/superpowers/plans/2026-12-15-i18n-stage1-mechanism.md docs/superpowers/plans/
git add docs/superpowers
git commit -m "docs(i18n): add i18n support spec and stage 1 plan" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 5: Confirm Babel is installed in the venv (needed from Task 1)**

```bash
.venv/bin/pip install babel
.venv/bin/pybabel --version
```

Expected: a version number. (Task 8 adds it to the `dev` extras so `make setup` does this for everyone.)

---

### Task 1: Translation core (`flint/core/i18n.py`, `pixie/i18n.py`) with tests

**Files:**
- Create: `pixie/i18n.py`, `flint/core/i18n.py`
- Modify: `tests/conftest.py` (append fixture)
- Test: `pixie/tests/test_i18n.py`, `tests/test_i18n.py`

- [ ] **Step 1: Write the pixie hook tests**

Create `pixie/tests/test_i18n.py`:

```python
from __future__ import annotations

from pixie import i18n


def teardown_function() -> None:
    i18n.set_translator(None)


def test_identity_by_default():
    assert i18n.tr("Scan") == "Scan"


def test_translator_is_applied():
    i18n.set_translator(lambda s: s.upper())
    assert i18n.tr("scan") == "SCAN"


def test_empty_string_bypasses_the_translator():
    i18n.set_translator(lambda s: "CATALOG HEADER")
    assert i18n.tr("") == ""


def test_marker_returns_text_untouched():
    i18n.set_translator(lambda s: s.upper())
    assert i18n.N_("scan") == "scan"


def test_none_resets_to_identity():
    i18n.set_translator(lambda s: s.upper())
    i18n.set_translator(None)
    assert i18n.tr("scan") == "scan"
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd pixie && ../.venv/bin/pytest tests/test_i18n.py -v; cd ..`
Expected: FAIL / ERROR, `ImportError: cannot import name 'i18n' from 'pixie'`.

- [ ] **Step 3: Implement the pixie hook**

Create `pixie/i18n.py`:

```python
"""Translation hook for pixie.

pixie must not import ``flint.*``, so it cannot own a catalog. Instead the host
points this hook at its translator (flint does it in ``set_language``); until
then every string is returned unchanged, which keeps pixie usable standalone.
"""
from __future__ import annotations

from collections.abc import Callable

Translator = Callable[[str], str]


def _identity(msgid: str) -> str:
    return msgid


_translator: Translator = _identity


def set_translator(fn: Translator | None) -> None:
    """Install the host translator. ``None`` restores the identity."""
    global _translator
    _translator = fn if fn is not None else _identity


def tr(msgid: str) -> str:
    """Translate *msgid*. The empty string is never translated (gettext would
    return the catalog header for it)."""
    if not msgid:
        return msgid
    return _translator(msgid)


def N_(msgid: str) -> str:
    """Mark *msgid* for extraction without translating it (class attributes,
    module constants). Translate at the point of use with ``tr()``."""
    return msgid
```

- [ ] **Step 4: Run to verify it passes**

Run: `cd pixie && ../.venv/bin/pytest tests/test_i18n.py -v; cd ..`
Expected: 5 passed.

- [ ] **Step 5: Add the `use_language` fixture**

Append to `tests/conftest.py`:

```python


import pytest  # noqa: E402


@pytest.fixture
def use_language(tmp_path, monkeypatch):
    """Activate a throwaway catalog, e.g.
    ``use_language("pt_BR", {"Scan": "Escanear"})``.

    ``contexts`` maps ``(context, msgid)`` to msgstr; ``plurals`` maps
    ``(singular, plural)`` to a tuple of forms. Points ``i18n.LOCALE_DIR`` at a
    temp dir for the test and restores English afterwards.
    """
    from babel.messages import Catalog
    from babel.messages.mofile import write_mo

    from flint.core import i18n

    monkeypatch.setattr(i18n, "LOCALE_DIR", tmp_path)

    def activate(lang, messages=None, *, contexts=None, plurals=None):
        catalog = Catalog(locale=lang, domain="flint")
        for msgid, msgstr in (messages or {}).items():
            catalog.add(msgid, msgstr)
        for (ctx, msgid), msgstr in (contexts or {}).items():
            catalog.add(msgid, msgstr, context=ctx)
        for ids, forms in (plurals or {}).items():
            catalog.add(ids, forms)
        target = tmp_path / lang / "LC_MESSAGES"
        target.mkdir(parents=True, exist_ok=True)
        with open(target / "flint.mo", "wb") as fh:
            write_mo(fh, catalog)
        i18n.set_language(lang)

    yield activate
    i18n.set_language("en")
```

- [ ] **Step 6: Write the flint core tests**

Create `tests/test_i18n.py`:

```python
from __future__ import annotations

from flint.core import i18n


def test_default_language_returns_msgid_unchanged():
    i18n.set_language("en")
    assert i18n.tr("Scan") == "Scan"


def test_translates_when_a_catalog_exists(use_language):
    use_language("pt_BR", {"Scan": "Escanear"})
    assert i18n.tr("Scan") == "Escanear"
    assert i18n.get_language() == "pt_BR"


def test_missing_msgid_falls_back_to_english(use_language):
    use_language("pt_BR", {"Scan": "Escanear"})
    assert i18n.tr("Not translated") == "Not translated"


def test_unknown_language_falls_back_to_english():
    i18n.set_language("xx_YY")
    assert i18n.tr("Scan") == "Scan"


def test_empty_msgid_is_not_the_catalog_header(use_language):
    use_language("pt_BR", {"Scan": "Escanear"})
    assert i18n.tr("") == ""


def test_ptr_uses_the_context(use_language):
    use_language(
        "pt_BR",
        contexts={("wifi-security", "Open"): "Aberta", ("file", "Open"): "Abrir"},
    )
    assert i18n.ptr("wifi-security", "Open") == "Aberta"
    assert i18n.ptr("file", "Open") == "Abrir"


def test_ntr_picks_the_plural_form(use_language):
    use_language(
        "pt_BR",
        plurals={("1 network", "{n} networks"): ("1 rede", "{n} redes")},
    )
    assert i18n.ntr("1 network", "{n} networks", 1) == "1 rede"
    assert i18n.ntr("1 network", "{n} networks", 3) == "{n} redes"


def test_marker_does_not_translate(use_language):
    use_language("pt_BR", {"Scan": "Escanear"})
    assert i18n.N_("Scan") == "Scan"


def test_set_language_wires_the_pixie_translator(use_language):
    from pixie import i18n as pixie_i18n

    use_language("pt_BR", {"Scan": "Escanear"})
    assert pixie_i18n.tr("Scan") == "Escanear"


def test_available_languages_lists_english_first_then_catalogs(use_language):
    use_language("pt_BR", {"Scan": "Escanear"})
    assert i18n.available_languages() == ["en", "pt_BR"]


def test_available_languages_without_catalogs_is_english_only(tmp_path):
    assert i18n.available_languages(tmp_path) == ["en"]
```

- [ ] **Step 7: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py -v`
Expected: FAIL, `ImportError: cannot import name 'i18n' from 'flint.core'`.

- [ ] **Step 8: Implement the core**

Create `flint/core/i18n.py`:

```python
"""Runtime translation (gettext, English text as msgid) — see ADR-0042.

    from flint.core.i18n import tr, N_

    label = tr("Scan")                 # translate at the point of use
    name = N_("Settings")              # class attribute: mark only, translate where read

A missing catalog or a missing msgid returns the English text, so partially
translated languages degrade gracefully.
"""
from __future__ import annotations

import gettext
from pathlib import Path

import pixie.i18n as _pixie_i18n

DOMAIN = "flint"
DEFAULT_LANGUAGE = "en"
LOCALE_DIR = Path(__file__).resolve().parent.parent / "locale"

_catalog: gettext.NullTranslations = gettext.NullTranslations()
_language: str = DEFAULT_LANGUAGE


def set_language(code: str, locale_dir: Path | None = None) -> None:
    """Activate language *code* (e.g. ``"pt_BR"``) and point pixie at it."""
    global _catalog, _language
    base = locale_dir if locale_dir is not None else LOCALE_DIR
    _catalog = gettext.translation(
        DOMAIN, localedir=str(base), languages=[code], fallback=True
    )
    _language = code
    _pixie_i18n.set_translator(tr)


def get_language() -> str:
    return _language


def tr(msgid: str) -> str:
    """Translate *msgid*. The empty string is never translated (gettext would
    return the catalog header for it)."""
    if not msgid:
        return msgid
    return _catalog.gettext(msgid)


def ptr(context: str, msgid: str) -> str:
    """Translate *msgid* in *context* (same English word, different meanings)."""
    return _catalog.pgettext(context, msgid)


def ntr(singular: str, plural: str, n: int) -> str:
    """Plural-aware translation. Format the result yourself: ``.format(n=n)``."""
    return _catalog.ngettext(singular, plural, n)


def N_(msgid: str) -> str:
    """Mark *msgid* for extraction without translating it."""
    return msgid


def available_languages(locale_dir: Path | None = None) -> list[str]:
    """``["en", ...]``: English plus every language with a compiled catalog."""
    base = locale_dir if locale_dir is not None else LOCALE_DIR
    found = sorted(
        p.parent.parent.name
        for p in base.glob(f"*/LC_MESSAGES/{DOMAIN}.mo")
    )
    return [DEFAULT_LANGUAGE, *found]
```

- [ ] **Step 9: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py -v`
Expected: 11 passed.

- [ ] **Step 10: Commit**

```bash
git add pixie/i18n.py flint/core/i18n.py tests/conftest.py tests/test_i18n.py pixie/tests/test_i18n.py
git commit -m "feat(i18n): add gettext translation core and pixie hook" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: `Prefs.language`

**Files:**
- Modify: `flint/core/prefs.py:12-21` (dataclass) and `:60-72` (load)
- Test: `tests/test_prefs.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_prefs.py`:

```python


def test_prefs_language_defaults_to_english():
    assert Prefs().language == "en"


def test_prefsstore_language_round_trips(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(language="pt_BR"))
    assert PrefsStore.load().language == "pt_BR"


def test_prefsstore_load_old_file_without_language(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text('{"theme": "light"}')
    p = PrefsStore.load()
    assert p.theme == "light"
    assert p.language == "en"
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_prefs.py -v -k language`
Expected: FAIL, `AttributeError` / `TypeError: unexpected keyword argument 'language'`.

- [ ] **Step 3: Implement**

In `flint/core/prefs.py`, add the field after `monitor_source`:

```python
    monitor_source: str = "dongle"  # "dongle" or "onboard" (nexmon)
    language: str = "en"  # gettext language code, e.g. "pt_BR"
```

and in `PrefsStore.load`, after the `monitor_source=` line:

```python
                monitor_source=data.get("monitor_source", "dongle"),
                language=str(data.get("language", "en")),
```

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_prefs.py -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add flint/core/prefs.py tests/test_prefs.py
git commit -m "feat(i18n): add Prefs.language" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Fix Settings dropping prefs it does not edit

`SettingsTool.on_key("BACK")` builds `Prefs(...)` from 7 fields, so `show_home`, `monitor_source` (and the new `language`) silently reset to defaults every time Settings is closed. Reproduce first, then fix.

**Files:**
- Modify: `tools/system/settings.py:1-4` (imports), `:35-43` (`__init__`), `:85-93` (`init`), `:104-117` (`on_key`)
- Test: `tests/test_settings_tool.py` (append)

- [ ] **Step 1: Write the failing reproduction**

Append to `tests/test_settings_tool.py`:

```python


def test_back_preserves_prefs_that_settings_does_not_edit():
    """Regression: BACK used to rebuild Prefs from 7 fields and reset the rest."""
    from flint.core.prefs import Prefs

    stored = Prefs(show_home=False, monitor_source="onboard", language="pt_BR")
    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=stored):
        tool.init(MagicMock())
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(MagicMock(), "BACK")
    saved = mock_save.call_args.args[0]
    assert saved.show_home is False
    assert saved.monitor_source == "onboard"
    assert saved.language == "pt_BR"
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_settings_tool.py::test_back_preserves_prefs_that_settings_does_not_edit -v`
Expected: FAIL, `assert True is False` (`show_home` was reset).

- [ ] **Step 3: Fix**

In `tools/system/settings.py`: add `import dataclasses` below `from __future__ import annotations`; in `__init__` add `self._prefs: Prefs = Prefs()`; in `init`, right after `prefs = PrefsStore.load()` add `self._prefs = prefs`; replace the save block in `on_key`:

```python
        if key == "BACK":
            PrefsStore.save(dataclasses.replace(
                self._prefs,
                theme=self._theme,
                menu_mode=self._menu_mode,
                shortcut_up=self._shortcut_up,
                shortcut_down=self._shortcut_down,
                shortcut_left=self._shortcut_left,
                shortcut_right=self._shortcut_right,
                beep_enabled=self._beep_enabled,
            ))
            return "RELOAD"
```

- [ ] **Step 4: Run the whole settings test file**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_settings_tool.py -v`
Expected: all pass, including the existing `assert_called_once_with(Prefs(...))` tests (the stored prefs there are defaults, so equality holds).

- [ ] **Step 5: Commit**

```bash
git add tools/system/settings.py tests/test_settings_tool.py
git commit -m "fix(settings): keep prefs the Settings tool does not edit on save" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Shell applies the language and translates menu labels

**Files:**
- Modify: `flint/shell/shell.py` (imports, `_build`, the two `_build_home_*` functions)
- Test: `tests/test_chrome_i18n.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_chrome_i18n.py`:

```python
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from flint.core.prefs import Prefs
from flint.shell import shell as shell_mod


def _registry():
    tool = SimpleNamespace(id="settings", name="Settings", category="System", icon=None)
    registry = MagicMock()
    registry.categories.return_value = ["System"]
    registry.all.return_value = [tool]
    return registry


def _labels(screen):
    return [item.label for item in screen._items]


def test_build_applies_the_saved_language():
    sh = shell_mod.Shell.__new__(shell_mod.Shell)
    ctx = MagicMock()
    with patch.object(shell_mod.PrefsStore, "load", return_value=Prefs(language="pt_BR", show_home=False)), \
         patch.object(shell_mod.i18n, "set_language") as set_language, \
         patch.object(shell_mod, "_build_home_carousel", return_value=MagicMock()), \
         patch.object(shell_mod, "AppShell"), \
         patch.object(shell_mod, "NavStack"):
        sh._build(ctx, MagicMock())
    set_language.assert_called_once_with("pt_BR")


def test_home_list_translates_category_labels(use_language):
    use_language("pt_BR", {"System": "Sistema"})
    screen = shell_mod._build_home_list(_registry(), MagicMock(), MagicMock(), show_exit=False)
    assert _labels(screen) == ["Sistema"]


def test_home_carousel_translates_category_labels(use_language):
    use_language("pt_BR", {"System": "Sistema"})
    screen = shell_mod._build_home_carousel(_registry(), MagicMock(), MagicMock(), show_exit=False)
    assert _labels(screen) == ["Sistema"]


def test_category_submenu_translates_title_and_tool_names(use_language):
    use_language("pt_BR", {"System": "Sistema", "Settings": "Configurações"})
    stack = MagicMock()
    screen = shell_mod._build_home_list(_registry(), stack, MagicMock(), show_exit=False)
    screen._on_select(0)
    pushed = stack.push.call_args.args[0]
    assert pushed.module_name == "Sistema"
    assert _labels(pushed)[0] == "Configurações"


def test_untranslated_menu_stays_english():
    screen = shell_mod._build_home_list(_registry(), MagicMock(), MagicMock(), show_exit=False)
    assert _labels(screen) == ["System"]
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_chrome_i18n.py -v`
Expected: FAIL, `AttributeError: module 'flint.shell.shell' has no attribute 'i18n'` and label mismatches.

- [ ] **Step 3: Implement**

In `flint/shell/shell.py` add, with the other imports:

```python
from flint.core import i18n
from flint.core.i18n import tr
```

In `Shell._build`, right after `prefs = PrefsStore.load()`:

```python
        i18n.set_language(prefs.language)
```

Then translate the display strings only (logic still compares the raw `t.category` and `t.name`):

```bash
sed -i \
 -e 's/label=t\.name,/label=tr(t.name),/g' \
 -e 's/label="Shell Tools"/label=tr("Shell Tools")/g' \
 -e 's/module_name="Shell Tools"/module_name=tr("Shell Tools")/g' \
 -e 's/module_name=cat)/module_name=tr(cat))/g' \
 -e 's/label=cat,/label=tr(cat),/g' \
 -e 's/module_name="Home"/module_name=tr("Home")/g' \
 flint/shell/shell.py
grep -n 'label="\|module_name="' flint/shell/shell.py
```

Expected from the grep: no output. Also check parenthesis balance of the `module_name=tr(cat)))` lines by running the next step.

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_chrome_i18n.py -v`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add flint/shell/shell.py tests/test_chrome_i18n.py
git commit -m "feat(i18n): apply saved language and translate shell menu labels" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: `ToolScreen` translates name, error title and help

**Files:**
- Modify: `flint/ui/tool_screen.py` (import; `_render_error`; `module_name`; help branch of `on_key`)
- Test: `tests/test_chrome_i18n.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chrome_i18n.py`:

```python


def _tool(**extra):
    base = dict(id="demo", name="Settings", init=lambda ctx: None, deinit=lambda ctx: None)
    base.update(extra)
    return SimpleNamespace(**base)


def test_tool_screen_module_name_is_translated(use_language):
    from flint.ui.tool_screen import ToolScreen

    use_language("pt_BR", {"Settings": "Configurações"})
    assert ToolScreen(_tool(), MagicMock()).module_name == "Configurações"


def test_tool_screen_help_title_and_body_are_translated(use_language):
    from flint.ui.tool_screen import ToolScreen

    use_language("pt_BR", {"Settings": "Configurações", "# Controls\nOK  Save": "# Controles\nOK  Salvar"})
    screen = ToolScreen(_tool(help_text="# Controls\nOK  Save"), MagicMock())
    with patch("flint.ui.tool_screen.InfoPanel") as panel, \
         patch("flint.ui.tool_screen._make_text_painter") as painter:
        screen.on_key("HELP")
    assert panel.call_args.kwargs["title"] == "CONFIGURAÇÕES"
    painter.assert_called_once_with("# Controles\nOK  Salvar")
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_chrome_i18n.py -v -k tool_screen`
Expected: FAIL, assertion shows `'Settings'` instead of `'Configurações'`.

- [ ] **Step 3: Implement**

In `flint/ui/tool_screen.py`:

- add `from flint.core.i18n import tr` after the `pixie` imports;
- in `_render_error`: `draw.text(..., "! Tool Error", ...)` → `tr("! Tool Error")` and `draw.text(..., tool_name, ...)` → `tr(tool_name)`;
- `module_name` → `return tr(self._tool.name)`;
- in the help branch: `title=tr(self._tool.name).upper(),` and `_make_text_painter(tr(text or ""))`.

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_chrome_i18n.py tests/test_tool_screen*.py -v`
Expected: all pass (if the glob matches no file, run `tests/test_chrome_i18n.py` alone).

- [ ] **Step 5: Commit**

```bash
git add flint/ui/tool_screen.py tests/test_chrome_i18n.py
git commit -m "feat(i18n): translate tool name, error title and help in ToolScreen" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 6: pixie chrome strings (carousel, list menu, status bar)

Only the strings pixie owns. Action-bar labels and modal buttons come from callers, so they are translated at the call sites in Stage 2.

**Files:**
- Modify: `pixie/screens/carousel_screen.py:37,144-146`, `pixie/screens/list_menu_screen.py:61,268-275`, `pixie/status_bar.py:28,117`
- Test: `tests/test_chrome_i18n.py` (append), `tests/test_status_bar.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chrome_i18n.py`:

```python


def _translate_with(mapping):
    from pixie import i18n as pixie_i18n

    pixie_i18n.set_translator(lambda s: mapping.get(s, s))


def test_carousel_exit_item_and_hints_are_translated():
    from PIL import Image, ImageDraw
    from pixie.screens.carousel_screen import CarouselItem, CarouselScreen
    from pixie.theme_provider import MockThemeProvider
    from pixie import i18n as pixie_i18n

    _translate_with({"Exit": "Sair", "Navigate": "Navegar", "Select": "Selecionar", "Exit app": "Sair do app"})
    try:
        screen = CarouselScreen(
            items=[CarouselItem(label="A")], on_select=lambda i: None, module_name="X", show_exit=True
        )
        assert screen._items[-1].label == "Sair"
        img = Image.new("RGB", (320, 170))
        with patch("pixie.screens.carousel_screen.render_key_hints") as hints:
            screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
        assert hints.call_args.kwargs["hints"] == [
            ("◄ ►", "Navegar"), ("OK", "Selecionar"), ("ESC 1s", "Sair do app")
        ]
    finally:
        pixie_i18n.set_translator(None)


def test_list_menu_exit_item_and_hints_are_translated():
    from PIL import Image, ImageDraw
    from pixie.screens.list_menu_screen import ListMenuItem, ListMenuScreen
    from pixie.theme_provider import MockThemeProvider
    from pixie import i18n as pixie_i18n

    _translate_with({"Exit": "Sair", "Scroll": "Rolar", "Open": "Abrir", "Back": "Voltar"})
    try:
        screen = ListMenuScreen(
            items=[ListMenuItem(label="A")], on_select=lambda i: None, module_name="X", show_exit=False
        )
        img = Image.new("RGB", (320, 170))
        with patch("pixie.screens.list_menu_screen.render_key_hints") as hints:
            screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
        assert hints.call_args.kwargs["hints"] == [("▲▼", "Rolar"), ("OK", "Abrir"), ("ESC", "Voltar")]
        with_exit = ListMenuScreen(
            items=[ListMenuItem(label="A")], on_select=lambda i: None, module_name="X", show_exit=True
        )
        assert with_exit._items[-1].label == "Sair"
    finally:
        pixie_i18n.set_translator(None)
```

Append to `tests/test_status_bar.py`:

```python


def test_help_marker_is_translated():
    from pixie import i18n as pixie_i18n

    pixie_i18n.set_translator(lambda s: {"h:help": "h:ajuda"}.get(s, s))
    try:
        assert "h:ajuda" in _render_spy(help_hint=True)
    finally:
        pixie_i18n.set_translator(None)
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_chrome_i18n.py tests/test_status_bar.py -v -k "carousel or list_menu or help_marker"`
Expected: FAIL (labels/hints still English).

- [ ] **Step 3: Implement**

Add `from pixie.i18n import N_, tr` (status bar) / `from pixie.i18n import tr` (screens) to each file, then:

- `carousel_screen.py:37` → `CarouselItem(label=tr("Exit"), icon=_EXIT_ICON)`; hints block → `hints = [("◄ ►", tr("Navigate")), ("OK", tr("Select"))]` and `hints.append(("ESC 1s", tr("Exit app")))`.
- `list_menu_screen.py:61` → `ListItem(label=tr("Exit"), icon=_EXIT_ICON)`; hints block → `[("▲▼", tr("Scroll")), ("◄ ►", tr("Cycle"))]`, `[("▲▼", tr("Scroll")), ("OK", tr("Open"))]`, `("ESC 1s", tr("Exit app"))`, `("ESC", tr("Back"))`.
- `status_bar.py:28` → `HELP_MARKER = N_("h:help")`; the draw call at `:117` → `tr(HELP_MARKER)`.

Before editing `status_bar.py`, confirm nothing measures `HELP_MARKER` width: `grep -n HELP_MARKER -r pixie flint` should show only the definition and the draw call.

- [ ] **Step 4: Run to verify it passes, including the pixie suite in isolation**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_chrome_i18n.py tests/test_status_bar.py tests/test_list_menu_screen.py tests/test_carousel_screen.py -v`
Expected: all pass (drop `tests/test_carousel_screen.py` if the file does not exist).
Then: `make test-pixie`. Expected: all pass (proves pixie still has no `flint.*` import).

- [ ] **Step 5: Commit**

```bash
git add pixie/screens/carousel_screen.py pixie/screens/list_menu_screen.py pixie/status_bar.py tests/test_chrome_i18n.py tests/test_status_bar.py
git commit -m "feat(i18n): translate pixie carousel, list menu and status bar chrome" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 7: Migrate the Settings tool

**Files:**
- Modify: `tools/system/settings.py`
- Test: `tests/test_settings_tool.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_settings_tool.py`:

```python


def test_class_attributes_stay_plain_english():
    assert SettingsTool.name == "Settings"
    assert SettingsTool.category == "System"


def test_settings_rows_are_translated(use_language):
    use_language(
        "pt_BR",
        {"Theme": "Tema", "Menu": "Menu", "Beep": "Bipe", "Shortcut ▲": "Atalho ▲"},
    )
    tool = _tool()
    labels = [item.label for item in tool._screen._items]
    assert labels[:4] == ["Tema", "Menu", "Bipe", "Atalho ▲"]
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_settings_tool.py -v -k "plain_english or translated"`
Expected: `test_settings_rows_are_translated` FAILS (labels English); the plain-English test passes already and must keep passing.

- [ ] **Step 3: Implement**

In `tools/system/settings.py`:

```python
from flint.core.i18n import N_, tr
```

- `_DIR_LABELS` entries become `N_("Shortcut ▲")`, `N_("Shortcut ▼")`, `N_("Shortcut ◄")`, `N_("Shortcut ►")`.
- `name = N_("Settings")`, `category = N_("System")`, and `help_text = N_("""\ … """)` (keep the text byte-identical).
- In `_build_screen`: `label=tr("Theme")`, `label=tr("Menu")`, `label=tr("Beep")`, `label=tr(label)` in the shortcut loop, `module_name=tr("Settings")`.
- Choice values (`dark-cyan`, `carousel`, `on`/`off`) are stored values shown raw; they stay as they are in Stage 1.

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_settings_tool.py tests/test_tool_registry*.py -v`
Expected: all pass (drop the registry glob if it matches nothing; the point is that `N_()` on `name`/`category` did not break registry validation).

- [ ] **Step 5: Commit**

```bash
git add tools/system/settings.py tests/test_settings_tool.py
git commit -m "feat(i18n): migrate the Settings tool to tr()/N_()" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Extraction, compile and packaging

**Files:**
- Create: `babel.cfg`, `flint/locale/flint.pot` (generated)
- Modify: `Makefile`, `pyproject.toml`
- Test: `tests/test_i18n.py` (append)

- [ ] **Step 1: Write the failing packaging test**

Append to `tests/test_i18n.py`:

```python


def test_compiled_catalogs_are_declared_as_package_data():
    import tomllib
    from pathlib import Path

    data = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())
    assert "locale/*/LC_MESSAGES/*.mo" in data["tool"]["setuptools"]["package-data"]["flint"]


def test_babel_is_a_dev_dependency():
    import tomllib
    from pathlib import Path

    data = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())
    assert any(dep.lower().startswith("babel") for dep in data["project"]["optional-dependencies"]["dev"])
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py -v -k "package_data or dev_dependency"`
Expected: FAIL.

- [ ] **Step 3: `pyproject.toml`**

Add `"babel"` to the `dev` list (line 25), add `"locale/*/LC_MESSAGES/*.mo",` to the `"flint"` package-data list, and register the guard script next to the others:

```toml
i18n-guard = "flint.lint.i18n_guard:main"
```

- [ ] **Step 4: `babel.cfg`**

```ini
[python: flint/**.py]
[python: pixie/**.py]
[python: tools/**.py]
```

- [ ] **Step 5: `Makefile`**

Add `i18n-extract i18n-compile i18n-init` to the `.PHONY` line, then add the targets (recipes use tabs):

```make
I18N_KEYWORDS := -k tr -k N_ -k ptr:1c,2 -k ntr:1,2

i18n-extract:
	$(VENV)/bin/pybabel extract -F babel.cfg $(I18N_KEYWORDS) --no-location --sort-output \
	  --project flint -o flint/locale/flint.pot .

# make i18n-init LANG_CODE=pt_BR
i18n-init:
	$(VENV)/bin/pybabel init -D flint -i flint/locale/flint.pot -d flint/locale -l $(LANG_CODE)

# .mo files are build artifacts (gitignored): compile before packaging.
i18n-compile:
	@if ls flint/locale/*/LC_MESSAGES/flint.po >/dev/null 2>&1; then \
	  $(VENV)/bin/pybabel compile -D flint -d flint/locale; \
	else \
	  echo "[i18n] no catalogs to compile"; \
	fi
```

Make `i18n-compile` run in `setup` (add `@$(MAKE) i18n-compile` after the `pip install` line) and as a prerequisite of the three package targets: `deb: build-helpers i18n-compile`, and the same for `deb-arm64` and `deb-armhf` (append to their existing prerequisites). Add `&& $(VENV)/bin/i18n-guard` at the end of the `lint` recipe (the guard is created in Task 9; do not run `make lint` before then).

- [ ] **Step 6: Reinstall so the new dev dependency and script exist, then extract**

```bash
.venv/bin/pip install -e ".[dev]"
make i18n-extract
grep -c '^msgid' flint/locale/flint.pot
grep -A1 'msgid "Settings"' flint/locale/flint.pot
```

Expected: a count above 10, and the `Settings` entry with an empty `msgstr`. Dynamic `tr(t.name)` calls are not extracted by design; only literals and `N_("…")` are.

- [ ] **Step 7: Prove the template is usable by creating and compiling a throwaway catalog**

```bash
make i18n-init LANG_CODE=pt_BR
make i18n-compile
test -f flint/locale/pt_BR/LC_MESSAGES/flint.mo && echo compiled
rm -rf flint/locale/pt_BR
```

Expected: `compiled`. The throwaway catalog is removed: Stage 1 ships no language catalogs.

- [ ] **Step 8: Confirm the deploy paths will carry `.mo` files in Stage 2**

```bash
grep -n "rsync" Makefile
```

If any rsync line filters by `.gitignore` (`--filter=':- .gitignore'`, `-F`) or excludes `*.mo`, add `--include='*.mo'` before the filter. If none does, nothing to change. Note the finding in the PR description either way.

- [ ] **Step 9: Run the tests and commit**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n.py -v` → all pass.

```bash
git add babel.cfg Makefile pyproject.toml flint/locale/flint.pot tests/test_i18n.py
git commit -m "build(i18n): add pybabel extract/compile targets and package-data" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 9: `i18n-guard` lint check

The guard only looks at files listed in `flint/lint/i18n_migrated.txt` and flags a bare string literal passed as `label=`, `title=` or `module_name=`. It is a heuristic ratchet, not a proof; Stage 2 PRs add each migrated file to the list.

**Files:**
- Create: `flint/lint/i18n_guard.py`, `flint/lint/i18n_migrated.txt`
- Test: `tests/test_i18n_guard.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_i18n_guard.py`:

```python
from __future__ import annotations

from pathlib import Path

from flint.lint import i18n_guard


def _setup(tmp_path: Path, source: str) -> tuple[Path, Path]:
    (tmp_path / "mod.py").write_text(source)
    migrated = tmp_path / "migrated.txt"
    migrated.write_text("# comment\nmod.py\n")
    return tmp_path, migrated


def test_bare_label_literal_fails(tmp_path, capsys):
    root, migrated = _setup(tmp_path, 'Item(label="Scan")\n')
    assert i18n_guard.main(repo_root=root, migrated_file=migrated) == 1
    assert "label='Scan'" in capsys.readouterr().out


def test_wrapped_literal_passes(tmp_path):
    root, migrated = _setup(tmp_path, 'Item(label=tr("Scan"), title=N_("x"), module_name=tr(cat))\n')
    assert i18n_guard.main(repo_root=root, migrated_file=migrated) == 0


def test_empty_string_is_allowed(tmp_path):
    root, migrated = _setup(tmp_path, 'Screen(module_name="")\n')
    assert i18n_guard.main(repo_root=root, migrated_file=migrated) == 0


def test_unlisted_files_are_ignored(tmp_path):
    (tmp_path / "other.py").write_text('Item(label="Scan")\n')
    migrated = tmp_path / "migrated.txt"
    migrated.write_text("")
    assert i18n_guard.main(repo_root=tmp_path, migrated_file=migrated) == 0


def test_listed_but_missing_file_fails(tmp_path, capsys):
    migrated = tmp_path / "migrated.txt"
    migrated.write_text("gone.py\n")
    assert i18n_guard.main(repo_root=tmp_path, migrated_file=migrated) == 1
    assert "gone.py" in capsys.readouterr().out


def test_the_shipped_migrated_list_is_clean():
    assert i18n_guard.main() == 0
```

- [ ] **Step 2: Run to verify it fails**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_guard.py -v`
Expected: FAIL, `ImportError: cannot import name 'i18n_guard'`.

- [ ] **Step 3: Implement the guard**

Create `flint/lint/i18n_guard.py`:

```python
"""i18n_guard — CI check: migrated files must translate user-visible text.

Files listed in ``flint/lint/i18n_migrated.txt`` may not pass a bare string
literal as ``label=``, ``title=`` or ``module_name=``; wrap it in ``tr()`` (or
``N_()`` for a marker). This is a heuristic ratchet: migrating a file means
adding it to the list, so it can never regress. Empty strings are allowed.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
_MIGRATED_FILE = Path(__file__).parent / "i18n_migrated.txt"
_TEXT_KWARGS = frozenset({"label", "title", "module_name"})


def _load_migrated(migrated_file: Path) -> list[str]:
    if not migrated_file.exists():
        return []
    return [
        line.strip()
        for line in migrated_file.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]


def _check_file(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return []
    violations: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.keyword) and node.arg in _TEXT_KWARGS):
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value.strip():
            violations.append(
                f"line {value.lineno}: {node.arg}={value.value!r} is a bare literal — wrap it in tr()"
            )
    return violations


def main(repo_root: Path | None = None, migrated_file: Path | None = None) -> int:
    root = repo_root or _REPO_ROOT
    failed: list[str] = []
    for rel in _load_migrated(migrated_file or _MIGRATED_FILE):
        path = root / rel
        if not path.exists():
            failed.append(f"  {rel}: listed in i18n_migrated.txt but not found")
            continue
        failed.extend(f"  {rel}: {v}" for v in _check_file(path))
    if failed:
        print("[i18n-guard] FAIL — untranslated user-visible text in migrated files:")
        print("\n".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Create `flint/lint/i18n_migrated.txt`:

```text
# Files whose user-visible text goes through tr()/N_(). Add a file here in the
# same PR that migrates it; i18n-guard then keeps it migrated.
flint/shell/shell.py
flint/ui/tool_screen.py
pixie/screens/carousel_screen.py
pixie/screens/list_menu_screen.py
pixie/status_bar.py
tools/system/settings.py
```

- [ ] **Step 4: Run to verify it passes**

Run: `FLINT_MOCK_HAL=1 PYTHONPATH=$PWD .venv/bin/pytest tests/test_i18n_guard.py -v`
Expected: 6 passed. If `test_the_shipped_migrated_list_is_clean` fails, the output names the file and line of a literal missed in Tasks 4–7: wrap it and re-run.

- [ ] **Step 5: Confirm the console script and the lint chain**

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/i18n-guard && echo guard-ok
```

Expected: `guard-ok`.

- [ ] **Step 6: Commit**

```bash
git add flint/lint/i18n_guard.py flint/lint/i18n_migrated.txt tests/test_i18n_guard.py
git commit -m "feat(i18n): add i18n-guard lint over the migrated-files list" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 10: ADR, contributor doc, spec amendments

**Files:**
- Create: `adr/architecture/0042-i18n-gettext-english-msgid.md`, `docs/i18n.md`
- Modify: `adr/INDEX.md`, `AGENTS.md` (Docs list), the spec

- [ ] **Step 1: Write the ADR**

Invoke the `adr-writer` skill (it creates the file and updates `adr/INDEX.md`). Number 0042, category Architecture, title "i18n: gettext with English text as msgid, translated at the consumption site". Decision content to record:

- **Context:** issue #338 asks for more languages; flint had no i18n; strings are inline literals across ~207 tool files and 94 shell-tool YAMLs.
- **Decision:** stdlib `gettext`, English text as msgid (`tr("Scan")`); `ptr`/`ntr` for context and plurals; translate where text is read (`shell.py`, `tool_screen.py`, pixie chrome), keep `name`/`category`/`help_text` plain `str` marked with `N_()`; pixie gets an identity hook wired by `set_language()` so it keeps zero `flint.*` imports; `.po` committed, `.mo` compiled at build and gitignored; Babel is a dev-only dependency; an opt-in `i18n_migrated.txt` ratchet guard.
- **Alternatives rejected:** key-based custom catalog (every call site rewritten, key churn); chrome-only translation as an end state (hybrid UI is not what the issue wants); lazy-string attributes (breaks registry validation and extraction).
- **Consequences:** changing an English string invalidates its translations; width limits (48 px action-bar labels) must be tested per catalog in Stage 2; CJK is blocked on a font spike.

- [ ] **Step 2: Write `docs/i18n.md`**

```markdown
# Internationalization (i18n)

flint translates its UI with stdlib `gettext`. The English text is the key.

## Writing translatable code

```python
from flint.core.i18n import tr, ptr, ntr, N_

label = tr("Scan")                                    # translate where text is used
name = N_("Settings")                                 # class attribute / constant: mark only
text = ntr("1 network", "{n} networks", n).format(n=n)  # plurals; format after translating
mode = ptr("wifi-security", "Open")                   # same word, different meaning
```

- Never concatenate translated fragments; put placeholders in the msgid
  (`tr("Found {n} networks").format(n=n)`).
- Tool `name`, `category` and `help_text` stay plain strings marked with `N_()`;
  the shell and `ToolScreen` translate them when they read them.
- Inside `pixie/`, import from `pixie.i18n` (it has no catalog of its own).
- Use `tr`, never `_`: `_` is a throwaway variable in this codebase.
- Not translated: tool ids, raw command output, domain terms (deauth, PMKID, handshake).

## Files

- `flint/locale/flint.pot` — generated by `make i18n-extract`; do not edit.
- `flint/locale/<lang>/LC_MESSAGES/flint.po` — the editable catalog (committed).
- `flint.mo` — compiled by `make i18n-compile` (run by `make setup` and `make deb`); gitignored.

## Adding a language

1. `make i18n-extract && make i18n-init LANG_CODE=pt_BR`
2. Translate `flint/locale/pt_BR/LC_MESSAGES/flint.po`.
3. `make i18n-compile`, then select it in Settings.
4. Action-bar labels must fit 48 px (about 6 characters) in every language.

## Migrating a file

Wrap its user-visible strings, add the file to `flint/lint/i18n_migrated.txt`
(`make lint` then runs `i18n-guard` on it), and re-run `make i18n-extract`.
```

- [ ] **Step 3: Add the docs link**

In `AGENTS.md`, in the `## Docs` list, add:

```markdown
- [docs/i18n.md](docs/i18n.md) — translating strings, adding a language, migrating a file
```

- [ ] **Step 4: Amend the spec so it matches what was built**

In `docs/superpowers/specs/2026-12-15-i18n-support-design.md`, add a section before `## Risks / unknowns`:

```markdown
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
```

- [ ] **Step 5: Commit**

```bash
git add adr docs AGENTS.md
git commit -m "docs(i18n): add ADR-0042, contributor guide and spec notes" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 11: Full verification and pull request into develop

**Files:** none.

- [ ] **Step 1: Lint**

Run: `make lint`
Expected: ruff, mypy, import-linter (including "pixie must not import flint"), all guards including `i18n-guard`: exit 0. Fix any finding before continuing.

- [ ] **Step 2: Full tests**

Run: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy make test` then `make test-pixie`
Expected: all pass. `test_init_returns_under_16ms` in the pmkid tests is known flaky on WSL2: re-run it alone before treating it as a regression.

- [ ] **Step 3: Confirm there is no visible change in English**

```bash
git diff origin/develop --stat -- flint/assets tools | head
```

Expected: only `tools/system/settings.py` appears under `tools/`. English output is unchanged because every `tr()` falls back to the msgid.

- [ ] **Step 4: Push the branch**

```bash
git push -u origin feat/i18n-support
```

- [ ] **Step 5: Open the pull request into develop**

```bash
gh pr create --base develop --head feat/i18n-support \
  --title "feat(i18n): add translation mechanism (English only)" \
  --body "$(cat <<'EOF'
## Summary

Stage 1 of the i18n work for #338: a gettext-based mechanism with English text as msgid, no language catalogs yet and no visible change. Stage 2 (pt-BR and a Language selector in Settings) and the follow-up issues come next.

- `flint/core/i18n.py`: `tr`, `ptr`, `ntr`, `N_`, `set_language`; falls back to the English text.
- `pixie/i18n.py`: identity hook so pixie keeps zero `flint.*` imports.
- `Prefs.language` (default `en`), applied in `Shell._build`.
- Menu labels, tool name/help in `ToolScreen`, and the pixie carousel/list-menu/status-bar chrome are translated at the point of use.
- `make i18n-extract` / `i18n-init` / `i18n-compile`, Babel as a dev dependency, `.mo` declared as package data, `i18n-guard` lint over an opt-in list of migrated files.
- Fixes a bug found on the way: the Settings tool rebuilt `Prefs` from 7 fields on exit, resetting `show_home` and `monitor_source` every time.
- ADR-0042, `docs/i18n.md`, spec and plan under `docs/superpowers/`.

## Tools affected (test on hardware)

Directly affected:
- `tools/system/settings.py` (`settings`): strings migrated; saving now preserves prefs it does not edit.

Indirectly affected (shared layers changed, tool files untouched):
- Every tool: the shell menus (`flint/shell/shell.py`) and `ToolScreen` (`flint/ui/tool_screen.py`) now route names, error title and help through `tr()`; pixie carousel, list menu and status bar chrome likewise. English output should be identical, so a quick pass over the home menu, one category submenu, a tool's help (`h`) and the status bar help marker is enough.

## Test plan

- [ ] `make lint` and `make test` and `make test-pixie` pass
- [ ] Home menu (carousel and list modes), a category submenu, `h` help panel and the status bar look unchanged in English
- [ ] Open Settings, change nothing, press ESC; confirm `show_home` and `monitor_source` in `~/.flint/prefs.json` are untouched

🤖 Generated with [Claude Code](https://claude.com/claude-code)
EOF
)"
```

Expected: a PR URL targeting `develop`. Report it to the user.

- [ ] **Step 6: After the PR is merged (not before), clean up**

```bash
cd /home/marivaldo/git/flint
git worktree remove ../flint-i18n
git branch -d feat/i18n-support
```
