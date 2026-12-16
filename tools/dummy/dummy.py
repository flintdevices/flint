from __future__ import annotations
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.ui.theme import Theme


@flint_tool
class DummyTool:
    id = "dummy"
    name = N_("Dummy")
    category = N_("System")
    icon = chr(0xF0C3)  # fa-flask
    help_text = N_("""\
Placeholder tool for testing and development.

# Controls
OK      No-op
ESC     Exit
""")
    hidden = True

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        c.rectangle([0, 0, img.width, img.height], fill=_t.bg)
        c.text((10, 10), tr("Dummy tool\nPress BACK to exit"), fill=_t.fg)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None
