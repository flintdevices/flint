from __future__ import annotations

from flint.core.i18n import N_
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class GatttoolTool(ShellTool):
    id = "gatttool"
    name = N_("Gatttool")
    category = N_("Bluetooth")
    icon = ""  # fa-bluetooth
    help_text = N_("""\
GATT attribute protocol tool for BLE devices.

# Controls
OK      Run
ESC     Exit
""")
    tool_yaml = "tools/ble/shell_tools/gatttool.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        device = str(v.get("device", "")).strip()
        adapter = str(v.get("adapter", "hci0")).strip()
        operation = str(v.get("operation", "primary")).strip()
        handle = str(v.get("handle", "")).strip()
        uuid = str(v.get("uuid", "")).strip()
        value = str(v.get("value", "")).strip()
        sec_level = str(v.get("sec_level", "low")).strip()

        argv = ["gatttool", "-i", adapter, "-b", device, "-l", sec_level, f"--{operation}"]
        if handle:
            argv.extend(["-a", handle])
        if uuid:
            argv.extend(["-u", uuid])
        if value:
            argv.extend(["-n", value])
        return argv

