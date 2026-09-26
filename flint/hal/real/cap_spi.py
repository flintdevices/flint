"""CapSpiResolver — resolve a cap's spidev path from a CapSpiDescriptor.

If the device is missing and the descriptor carries an overlay, load it at
runtime (argv only, never a shell): via `dtoverlay` directly when running as
root, otherwise via the overlay's packaging-installed setuid helper. If
neither is possible, raise CapSpiUnavailable with guidance toward the
one-time static `config.txt` setup. All I/O (device presence, privilege, exec,
sleep) is injectable so the logic is unit-tested without hardware.
"""
from __future__ import annotations

import os
import time
from typing import Callable

from flint.hal.cap_descriptor import CapSpiDescriptor
from flint.hal.real._privileged import helper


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
        helper_exists: "Callable[[str], bool] | None" = None,
        env: "dict[str, str] | None" = None,
        sleep: "Callable[[float], None] | None" = None,
        attempts: int = 20,
    ) -> None:
        self._d = descriptor
        self._exec = exec_fn
        self._exists = device_exists or os.path.exists
        self._is_root = is_root or (lambda: os.geteuid() == 0)
        self._helper_exists = helper_exists or (lambda p: os.access(p, os.X_OK))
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
        if self._exec is None:
            raise CapSpiUnavailable(f"{self._d.expected_dev} is missing and no exec function is available to load it")

        if self._is_root():
            argv = [
                "/usr/bin/timeout", "--signal=KILL", "5s",
                "/usr/bin/dtoverlay", "-d", overlay.overlay_dir, overlay.name,
            ]
        else:
            helper_path = helper(overlay.helper) if overlay.helper else None
            if helper_path is None or not self._helper_exists(helper_path):
                needs = f"the '{overlay.helper}' helper" if overlay.helper else "root"
                raise CapSpiUnavailable(
                    f"{self._d.expected_dev} needs the '{overlay.name}' overlay, which requires {needs} "
                    f"to load at runtime (not available here). Add 'dtoverlay={overlay.name}' to "
                    f"/boot/firmware/config.txt (one-time) or reinstall flint so the helper is present."
                )
            argv = [helper_path]

        rc, out = self._exec(argv)
        for _ in range(self._attempts):
            if self._exists(self._d.expected_dev):
                return self._d.expected_dev
            self._sleep(0.1)
        raise CapSpiUnavailable(
            f"loading overlay {overlay.name} via {argv[0]} (rc={rc}) but {self._d.expected_dev} "
            f"did not appear: {out.strip()}"
        )
