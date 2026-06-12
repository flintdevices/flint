from __future__ import annotations

from typing import Any

from flint.ui.screens.form_screen_base import FormRow, FormScreenBase

# ParamDef alias re-exported here for backward compat — ShellTool imports it
ParamDef = FormRow


class ParamScreen(FormScreenBase):
    """Form screen for ShellTool parameter entry.

    Extends FormScreenBase; adds build_argv() for YAML-driven arg construction.
    on_key() translates "SUBMIT" -> "RUN" to preserve the ShellTool contract.
    """

    def __init__(
        self,
        title: str,
        params: list[FormRow],
        args_order: list[str] | None = None,
        binary: str = "",
    ) -> None:
        super().__init__(title, params, button_label="RUN")
        self._args_order = args_order or []
        self._binary = binary

    def on_key(self, key: str) -> str | None:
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
            # Legacy positional mode (ping-style: args_order = ["-c", "count", "host"])
            i = 0
            while i < len(self._args_order):
                token = self._args_order[i]
                if token in self._values:
                    argv.append(str(self._values[token]))
                    i += 1
                else:
                    argv.append(token)
                    i += 1
            return argv

        # Flags mode (generated YAMLs)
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
                p_direct = next((p for p in self._rows if p.key == token), None)
                if p_direct and p_direct.required:
                    argv.append(str(val))
                elif val not in (None, "", 0):
                    argv.append(str(val))
                emitted_keys.add(token)
            else:
                argv.append(token)
        return argv
