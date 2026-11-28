from __future__ import annotations

from flint.core.dependency import Dependency
from flint.core.tool import flint_tool
from flint.shell.shell_tool import ShellTool


@flint_tool
class MsfvenomTool(ShellTool):
    """Generate a Metasploit payload via msfvenom (one-shot, no console)."""

    id = "msfvenom"
    icon = chr(0xF1E2)  # fa-bomb
    help_text = """\
Metasploit payload generator.

# Controls
OK      Generate
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/msfvenom.yaml"
    # Optional: Metasploit is ~1.5GB and not in Debian/RPi OS repos, so it must
    # not show up as a required (blocking) boot dependency.
    dependencies = [Dependency(name="msfvenom", required=False)]

    def _build_argv(self) -> list[str]:
        # msfvenom uses KEY=VALUE datastore options (LHOST=, LPORT=), which are
        # not flags, so the generic args_order builder cannot emit them.
        assert self._param_screen is not None
        v = self._param_screen.values

        payload = str(v.get("payload_custom", "")).strip() or str(v.get("payload", "")).strip()
        lhost = str(v.get("lhost", "")).strip()
        lport = int(v.get("lport", 4444))
        fmt = str(v.get("format", "elf")).strip()
        encoder = str(v.get("encoder", "")).strip()
        outfile = str(v.get("outfile", "")).strip()

        argv = ["msfvenom", "-p", payload]
        if lhost:
            argv.append(f"LHOST={lhost}")
        argv.append(f"LPORT={lport}")
        if encoder:
            argv.extend(["-e", encoder])
        argv.extend(["-f", fmt])
        if outfile:
            argv.extend(["-o", outfile])
        return argv
