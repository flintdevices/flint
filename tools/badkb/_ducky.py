"""DuckyScript -> a flat list of lines ready for ctx.hal.hid_inject(), one
call per resolved line. Resolves DEFAULT_DELAY/STRING_DELAY/REPEAT here
(script-level control flow) so the HAL only ever sees a single key/string/
delay action per call — the HAL stays the dumb transport, this stays the
only place that understands DuckyScript as a language.
"""
from __future__ import annotations

from flint.core.i18n import tr


class DuckyParseError(Exception):
    """Script can't be parsed; message is fit to show the user."""


def parse(script: str) -> list[str]:
    default_delay: int | None = None
    string_delay: int | None = None
    out: list[str] = []
    previous: str | None = None

    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("REM"):
            continue

        if line.startswith("DEFAULT_DELAY ") or line.startswith("DEFAULTDELAY "):
            default_delay = int(line.split(None, 1)[1])
            continue

        if line.startswith("STRING_DELAY "):
            string_delay = int(line.split(None, 1)[1])
            continue

        if line.startswith("REPEAT "):
            if previous is None:
                raise DuckyParseError(tr("REPEAT with no previous line to repeat"))
            count = int(line.split(None, 1)[1])
            for _ in range(count):
                out.append(previous)
                if default_delay:
                    out.append(f"DELAY {default_delay}")
            continue

        if line.startswith("STRING ") and string_delay:
            text = line[7:]
            for ch in text:
                out.append(f"STRING {ch}")
                out.append(f"DELAY {string_delay}")
            previous = line
            continue

        out.append(line)
        if default_delay:
            out.append(f"DELAY {default_delay}")
        previous = line

    return out
