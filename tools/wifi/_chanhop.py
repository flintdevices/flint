import time
from typing import Callable

CHANNELS_24: list[int] = list(range(1, 14))


def channel_hop_loop(
    ctx: object,
    iface: str,
    running: Callable[[], bool],
    channels: list[int] = CHANNELS_24,
    dwell_s: float = 0.3,
) -> None:
    idx = 0
    while running():
        ch = channels[idx % len(channels)]
        ctx.hal.sys_exec(["iw", "dev", iface, "set", "channel", str(ch)])  # type: ignore[attr-defined]
        idx += 1
        time.sleep(dwell_s)
