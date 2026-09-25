"""CapSpiResolver — resolve a cap's spidev path from a CapSpiDescriptor.

If the device is missing and the descriptor carries an overlay, load it at
runtime via `dtoverlay` (argv only, never a shell) when running as root.
Otherwise raise CapSpiUnavailable with guidance toward the one-time static
`config.txt` setup. All I/O (device presence, privilege, exec, sleep) is
injectable so the logic is unit-tested without hardware.
"""
from __future__ import annotations

import os
import time
from typing import Callable

from flint.hal.cap_descriptor import CapSpiDescriptor


class CapSpiUnavailable(RuntimeError):
    """The cap's spidev device could not be made available."""


class CapSpiResolver:
    def __init__(
        self,
        descriptor: CapSpiDescriptor,
        *,
        exec_fn: "Callable[[list[str]], tuple[int, str]] | None" = None,
        device_exists: "Callable[[str], bool] | None" = None,
        is_root: "Callable[[], bool] | None" = None,
        env: "dict[str, str] | None" = None,
        sleep: "Callable[[float], None] | None" = None,
        attempts: int = 20,
    ) -> None:
        self._d = descriptor
        self._exec = exec_fn
        self._exists = device_exists or os.path.exists
        self._is_root = is_root or (lambda: os.geteuid() == 0)
        self._env = env if env is not None else os.environ
        self._sleep = sleep or time.sleep
        self._attempts = max(1, attempts)

    def _candidates(self) -> list[str]:
        cands: list[str] = []
        if self._d.env_override:
            override = self._env.get(self._d.env_override)
            if override:
                cands.append(override)
        cands.append(self._d.expected_dev)
        cands.extend(self._d.probe_list)
        return cands

    def resolve(self) -> str:
        for cand in self._candidates():
            if self._exists(cand):
                return cand

        overlay = self._d.overlay
        if overlay is None:
            raise CapSpiUnavailable(
                f"{self._d.expected_dev} is not present and this cap defines no overlay"
            )
        if not self._is_root() or self._exec is None:
            raise CapSpiUnavailable(
                f"{self._d.expected_dev} needs the '{overlay.name}' overlay, which requires root "
                f"to load at runtime. Add 'dtoverlay={overlay.name}' to /boot/firmware/config.txt "
                f"(one-time) or install a sudoers rule for dtoverlay."
            )

        argv = [
            "/usr/bin/timeout", "--signal=KILL", "5s",
            "/usr/bin/dtoverlay", "-d", overlay.overlay_dir, overlay.name,
        ]
        rc, out = self._exec(argv)
        for _ in range(self._attempts):
            if self._exists(self._d.expected_dev):
                return self._d.expected_dev
            self._sleep(0.1)
        raise CapSpiUnavailable(
            f"ran dtoverlay {overlay.name} (rc={rc}) but {self._d.expected_dev} did not appear: {out}"
        )
