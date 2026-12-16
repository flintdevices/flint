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


def test_on_language_changed_listener_runs_after_set_language():
    """flint.display.theme relies on this to re-point the CJK fallback font
    (issue #204) without flint.core importing flint.display."""
    seen: list[str] = []
    i18n.on_language_changed(seen.append)
    try:
        i18n.set_language("pt_BR")
        i18n.set_language("en")
    finally:
        i18n._language_listeners.remove(seen.append)
    assert seen == ["pt_BR", "en"]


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
        plurals={
            ("1 network", "{n} networks"): (
                "1 rede",
                "{n} redes",
                "{n} redes",
            )
        },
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
