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
