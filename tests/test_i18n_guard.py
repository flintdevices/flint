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


def test_nfc_modules_are_all_listed_as_migrated():
    migrated = set(i18n_guard._load_migrated(i18n_guard._MIGRATED_FILE))
    expected = {
        "tools/nfc/_classic.py",
        "tools/nfc/_emv.py",
        "tools/nfc/_keys.py",
        "tools/nfc/_library.py",
        "tools/nfc/_ndef.py",
        "tools/nfc/_nfcfile.py",
        "tools/nfc/_visuals.py",
        "tools/nfc/emv_read.py",
        "tools/nfc/nfc.py",
        "tools/nfc/nfc_apdu.py",
        "tools/nfc/nfc_settings.py",
    }

    assert expected <= migrated


def test_ir_modules_are_all_listed_as_migrated():
    migrated = set(i18n_guard._load_migrated(i18n_guard._MIGRATED_FILE))
    expected = {
        "tools/ir/_encoders.py",
        "tools/ir/_irdb.py",
        "tools/ir/_library.py",
        "tools/ir/_parser.py",
        "tools/ir/_universal.py",
        "tools/ir/_visuals.py",
        "tools/ir/ir_remote.py",
        "tools/ir/ir_settings.py",
        "tools/ir/tvbgone.py",
    }

    assert expected <= migrated
