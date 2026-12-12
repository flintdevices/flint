"""Canonical on-disk root for everything flint writes outside its install
directory (ADR-0034): preferences, hardware config, user libraries
(NFC/IR/BadKB/Sub-GHz), the CLI auth token, the key-value storage database,
and loot all live under one root, ``~/.flint``.

``FLINT_HOME`` overrides the root (used by tests and dev tooling); production
code should never read it directly.
"""
from __future__ import annotations

import os
from pathlib import Path


def flint_home() -> Path:
    """The canonical flint data root: ``$FLINT_HOME``, else ``~/.flint``."""
    override = os.environ.get("FLINT_HOME")
    return Path(override) if override else Path.home() / ".flint"


def loot_dir(*parts: str) -> Path:
    """``<flint_home>/loot/<parts...>``, created on demand."""
    path = flint_home() / "loot"
    for part in parts:
        path = path / part
    path.mkdir(parents=True, exist_ok=True)
    return path
