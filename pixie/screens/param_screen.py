from __future__ import annotations

from pixie.screens.form_screen_base import FormRow, FormScreenBase

ParamDef = FormRow


class ParamScreen(FormScreenBase):
    """Form screen for ShellTool parameter entry."""

    def __init__(
        self,
        title: str,
        params: list[FormRow],
        args_order: list[str] | None = None,
        binary: str = "",
        has_keyboard: bool = True,
    ) -> None:
        super().__init__(title, params, button_label="RUN", has_keyboard=has_keyboard)
        self._args_order = args_order or []
        self._binary = binary

    def on_key(self, key: str) -> str | tuple | None:
        result = super().on_key(key)
        if result == "SUBMIT":
            return "RUN"
        return result

    @property
    def _params(self) -> list[FormRow]:
        return self._rows

    @property
    def module_name(self) -> str:
        return self._title

    def build_argv(self) -> list[str]:
        flag_to_param: dict[str, FormRow] = {}
        for p in self._rows:
            for f in getattr(p, "flags", []):
                flag_to_param[f] = p

        argv: list[str] = []
        if self._binary:
            argv.append(self._binary)

        if not flag_to_param:
            for token in self._args_order:
                if token in self._values:
                    argv.append(str(self._values[token]))
                else:
                    argv.append(token)
            return argv

        emitted_keys: set[str] = set()
        for token in self._args_order:
            if token in emitted_keys:
                continue
            if token in flag_to_param:
                p = flag_to_param[token]
                val = self._values.get(p.key)
                if p.type == "bool":
                    if val:
                        argv.append(token)
                else:
                    if val not in (None, "", 0):
                        argv.append(token)
                        argv.append(str(val))
                emitted_keys.add(p.key)
            elif token in self._values:
                val = self._values[token]
                if val not in (None, "", 0):
                    argv.append(str(val))
                emitted_keys.add(token)
            else:
                argv.append(token)

        for p in self._rows:
            if p.key not in emitted_keys:
                val = self._values.get(p.key)
                if p.type == "bool":
                    pass
                elif val not in (None, "", 0):
                    argv.append(str(val))

        return argv
