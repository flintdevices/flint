from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from flint.core import i18n
from tools.badkb import _payloaddb
from tools.badkb._ducky import DuckyParseError, parse
from tools.badkb._library import PayloadLibrary
from tools.badkb.badkb import BadKbTool
from tools.badkb.badkb_settings import BadKbSettingsTool


def test_settings_action_labels_default_to_english():
    i18n.set_language("en")

    assert BadKbSettingsTool()._action_labels() == ["Save", "Rand", "Reset"]


def test_browse_action_label_is_translated(use_language, tmp_path):
    use_language("pt_BR", {"Get DB": "Obter BD"})
    tool = BadKbTool(library=PayloadLibrary(root=tmp_path))

    assert tool._browse_actions()[0][0] == "Obter BD"


def test_settings_action_labels_translate_and_fall_back(use_language):
    use_language("pt_BR", {"Save": "Salvar", "Rand": "Aleat."})

    assert BadKbSettingsTool()._action_labels() == ["Salvar", "Aleat.", "Reset"]


def test_ducky_parse_error_is_translated(use_language):
    use_language(
        "pt_BR",
        {"REPEAT with no previous line to repeat": "Repetição sem linha anterior"},
    )

    with pytest.raises(DuckyParseError) as exc_info:
        parse("REPEAT 2\n")

    assert str(exc_info.value) == "Repetição sem linha anterior"


def test_empty_payload_database_message_is_translated(
    use_language, monkeypatch, tmp_path
):
    expected = "A lista de arquivos não contém cargas."
    use_language(
        "pt_BR",
        {"The file listing contained no payload files.": expected},
    )
    captured: dict[str, object] = {}

    def fake_fetch_tree_subdir(**kwargs):
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(_payloaddb, "fetch_tree_subdir", fake_fetch_tree_subdir)
    _payloaddb.download_database(tmp_path / "db", lambda *_: None)

    assert captured["empty_message"] == expected


def test_external_hid_error_detail_survives_translated_prefix(use_language, tmp_path):
    use_language(
        "pt_BR",
        {"HID device unavailable: {error}": "Dispositivo HID indisponível: {error}"},
    )
    payload = tmp_path / "payload.txt"
    payload.write_text("STRING hi\n")

    def fail_inject(*_args, **_kwargs):
        raise OSError("link lost")

    tool = BadKbTool(library=PayloadLibrary(root=tmp_path / "library"))
    tool._ctx = SimpleNamespace(hal=SimpleNamespace(hid_inject=fail_inject))
    tool._run_worker(tool._gen, Path(payload))

    assert tool._notice == "Dispositivo HID indisponível: link lost"
