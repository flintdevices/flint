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
        "e = tr(name)\n"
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
