import os

os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.context import FlintContext
from flint.hal.capabilities import DeviceCapabilities
from flint.hal.factory import get_hal
from tools.system import file_manager


def test_translated_new_folder_action_opens_inline_editor(monkeypatch, tmp_path):
    from tools.system.file_manager import FileManagerTool, _State

    (tmp_path / "folder").mkdir()
    ctx = FlintContext(hal=get_hal())
    capabilities = ctx.capabilities
    ctx.hal.capabilities = lambda: DeviceCapabilities(
        has_keyboard=True,
        display_width=capabilities.display_width,
        display_height=capabilities.display_height,
    )
    tool = FileManagerTool()
    tool._root = tmp_path
    tool.init(ctx)

    monkeypatch.setattr(
        file_manager,
        "tr",
        lambda msgid: {"New Folder": "Nova pasta"}.get(msgid, msgid),
        raising=False,
    )

    tool.on_key(ctx, "DOWN")  # skip ".." and focus the directory
    tool.on_key(ctx, "KEY1")  # open its action menu

    assert tool._context_menu._items[0] == "Nova pasta"
    tool.on_key(ctx, "OK")
    assert tool._state == _State.NEW_FOLDER
