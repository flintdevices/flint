"""Neutral cap-bus descriptors (pure data).

Imported by both the board profile (Sub-project 3) and the real Cap-Bus
adapters, so it must not import any real-HAL/driver module — this keeps the
profile -> real-HAL dependency acyclic.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CapOverlay:
    """A device-tree overlay that materialises a cap's spidev node.

    `helper` names a packaging-installed setuid helper (under the flint helper
    dir) that loads exactly this overlay, so an unprivileged process can
    trigger it without root or sudo.
    """
    name: str
    dtbo_path: str
    overlay_dir: str = "/boot/firmware/overlays"
    helper: str | None = None


@dataclass(frozen=True)
class CapSpiDescriptor:
    """How to locate a cap's spidev device.

    Resolution order: env override (if set) -> expected_dev -> probe_list ->
    load `overlay` (if set: directly when root, else via its setuid `helper`)
    then re-check expected_dev.
    """
    expected_dev: str
    probe_list: tuple[str, ...] = ()
    env_override: str | None = None
    overlay: CapOverlay | None = None
