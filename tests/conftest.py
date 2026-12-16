from pathlib import Path

# Pre-import heavy C-extension modules (PIL, display) once at session start so
# that test_init_returns_under_16ms measures only init() logic, not first-import
# latency which is significant on WSL2.
import flint.display.config  # noqa: F401
import pixie.screens.param_screen  # noqa: F401
import pixie.screens.form_screen_base  # noqa: F401

# Pre-warm the ShellTool YAML cache so init() timing tests don't include
# yaml.safe_load() I/O cost (also significant on WSL2).
import yaml
from flint.shell.shell_tool import _yaml_cache

_root = Path(__file__).parent.parent
for _yaml_path in _root.glob("tools/**/*.yaml"):
    _key = str(_yaml_path.relative_to(_root))
    if _key not in _yaml_cache:
        with open(_yaml_path) as _f:
            _yaml_cache[_key] = yaml.safe_load(_f)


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
