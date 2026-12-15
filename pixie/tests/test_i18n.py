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
