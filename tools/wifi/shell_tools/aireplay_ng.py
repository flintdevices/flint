from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.core.tool import flint_tool

_ATTACK_FLAGS: dict[str, str] = {
    "deauth":          "-0",
    "fake_auth":       "-1",
    "arp_replay":      "-3",
    "injection_test":  "-9",
}


@flint_tool
class AireplayNgTool(ShellTool):
    id = "aireplay_ng"
    name = "Aireplay-ng"
    category = "WiFi"
    icon = chr(0xF0E7)  # fa-bolt
    tool_yaml = "tools/wifi/shell_tools/aireplay_ng.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        attack = str(v.get("attack", "deauth"))
        interface = str(v.get("interface", "wlan0mon")).strip()
        bssid = str(v.get("bssid", "")).strip()
        client = str(v.get("client", "")).strip()
        count = int(v.get("count", 10))

        flag = _ATTACK_FLAGS.get(attack, "-0")
        argv = ["aireplay-ng", flag, str(count)]
        if bssid:
            argv.extend(["-a", bssid])
        if client:
            argv.extend(["-c", client])
        argv.append(interface)
        return argv

    def _start_run(self) -> None:
        argv = self._build_argv()
        self._output_screens = [OutputScreen(self.name, display_parser=self.display_parser)]
        self._screen_idx = 0
        self._active = "OUTPUT"

        def _run() -> None:
            try:
                self._proc = subprocess.Popen(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert self._proc.stdout is not None
                for line in iter(self._proc.stdout.readline, ""):
                    for screen in self._output_screens:
                        if hasattr(screen, "push_line"):
                            screen.push_line(line)
                self._proc.wait()
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(self._proc.returncode)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()
