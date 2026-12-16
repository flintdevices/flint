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

PO_PARTIAL = 'msgid "Scan"\nmsgstr "Escanear"\n\nmsgid "Stop"\nmsgstr ""\n'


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


def test_unknown_placeholder_in_translated_plural_form_fails_when_other_form_empty(
    tmp_path, capsys
):
    pot = 'msgid "1 network"\nmsgid_plural "{n} networks"\nmsgstr[0] ""\nmsgstr[1] ""\n'
    po = (
        'msgid "1 network"\nmsgid_plural "{n} networks"\n'
        'msgstr[0] "Achei {x}"\nmsgstr[1] ""\n'
    )
    locale, fresh = _tree(tmp_path, pot, po)
    assert _run(locale, fresh) == 1
    assert "{x}" in capsys.readouterr().out


def test_status_reports_coverage_and_never_fails(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, 'msgid "Scan"\nmsgstr "Escanear"\n\nmsgid "Stop"\nmsgstr ""\n')
    assert _run(locale, fresh, "--status") == 0
    out = capsys.readouterr().out
    assert "pt_BR" in out and "1/2" in out


def test_status_coverage_includes_source_entries_missing_from_catalog(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, 'msgid "Scan"\nmsgstr "Escanear"\n')
    assert _run(locale, fresh, "--status") == 0
    out = capsys.readouterr().out
    assert "pt_BR" in out and "1/2" in out


def _baseline(locale: Path, *ids: str) -> None:
    import json

    path = locale / "pt_BR" / "LC_MESSAGES" / "untranslated.json"
    path.write_text(json.dumps([json.dumps([None, i]) for i in ids]), encoding="utf-8")


def test_new_untranslated_entry_fails_against_baseline(tmp_path, capsys):
    locale, fresh = _tree(tmp_path, POT, PO_PARTIAL)
    _baseline(locale)
    assert _run(locale, fresh) == 1
    assert "untranslated" in capsys.readouterr().out


def test_baselined_untranslated_entry_passes(tmp_path):
    locale, fresh = _tree(tmp_path, POT, PO_PARTIAL)
    _baseline(locale, "Stop")
    assert _run(locale, fresh) == 0


def test_update_baseline_writes_current_gaps(tmp_path):
    locale, fresh = _tree(tmp_path, POT, PO_PARTIAL)
    assert _run(locale, fresh, "--update-baseline") == 0
    assert _run(locale, fresh) == 0
